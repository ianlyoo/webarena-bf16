"""Summarise complete scored trajectories and compare them to the stored report."""

import argparse
import collections
import csv
import hashlib
import io
import json
import statistics
from pathlib import Path
from urllib.parse import urlsplit

from judge import (
    API_VERSION,
    CLAUDE_SETTINGS,
    GEMINI_SETTINGS,
    LABELS,
    PRIMARY,
    SECONDARY,
)
from prepare import REV
from serve import MODEL, REVISION

ROOT = Path(__file__).resolve().parent
PORTS = {8082: "Shopping", 8083: "Admin", 8080: "Forum", 9001: "GitLab", 9003: "Map"}


def labels(episode):
    if not episode["judge_messages"]:
        if (
            episode.get("judges")
            or episode["group"] == "answer"
            or (episode["group"] == "page" and episode["rule_factor"] != 0)
        ):
            raise ValueError("Missing semantic prompt or spurious verdict")
        return None
    if episode["group"] == "rules" or len(episode["judge_messages"]) != 1:
        raise ValueError("Unexpected semantic prompt")
    pair = []
    for role, name, settings in (
        ("primary", PRIMARY, CLAUDE_SETTINGS),
        ("secondary", SECONDARY, GEMINI_SETTINGS),
    ):
        decision = episode.get("judges", {}).get(role)
        if (
            not decision
            or decision["model"] != name
            or decision["settings"] != settings
        ):
            raise ValueError("Missing judge or protocol mismatch")
        if (
            not decision["version"]
            or role == "primary"
            and (decision["version"] != name or decision["api_version"] != API_VERSION)
        ):
            raise ValueError("Judge version mismatch")
        verdict = decision["response"].strip().lower()
        if verdict not in LABELS:
            raise ValueError("Unresolved judgement")
        pair.append(verdict)
    return tuple(pair)


def sensitivity(episodes):
    eligible = [e for e in episodes if e["group"] != "rules"]
    pairs = [(e, labels(e)) for e in eligible]
    called = [(e, pair) for e, pair in pairs if pair]
    changes = [
        e["task_id"] for e, (a, b) in called if (a == "correct") != (b == "correct")
    ]
    exact = sum(a == b for _, (a, b) in called)
    secondary = sum(e["rule_factor"] * int(b == "correct") for e, (_, b) in called)
    return {
        "eligible": len(eligible),
        "called": len(called),
        "no_page_evidence": [e["task_id"] for e, pair in pairs if not pair],
        "exact_agreements": exact,
        "binary_agreements": len(called) - len(changes),
        "exact_disagreement_ids": [e["task_id"] for e, (a, b) in called if a != b],
        "binary_disagreement_ids": changes,
        "primary_successes": sum(e["score"] for e in eligible),
        "secondary_successes": secondary,
        "combined_secondary_successes": secondary
        + sum(e["score"] for e in episodes if e["group"] == "rules"),
    }


def metrics(episodes):
    if not episodes or any(e["score"] not in (0, 1) for e in episodes):
        raise ValueError("Missing episodes or judgements")
    n = len(episodes)
    steps = [s for e in episodes for s in e["steps"]]
    total = len(steps)
    successes = sum(e["score"] for e in episodes)
    exits = sum(e["stop"] == "exit" for e in episodes)
    limits = sum(e["stop"].startswith("Reach max steps") for e in episodes)
    invalid = sum(s["parse_error"] is not None for s in steps)
    generated = sum(s["usage"]["completion_tokens"] for s in steps)
    return {
        "n": n,
        "successes": successes,
        "success_pct": round(successes * 100 / n, 2),
        "steps": total,
        "steps_per_episode": round(total / n, 2),
        "exit_pct": round(exits * 100 / n, 2),
        "limit_pct": round(limits * 100 / n, 2),
        "other_stops": n - exits - limits,
        "invalid": invalid,
        "invalid_pct": round(invalid * 100 / total, 2),
        "execution_errors": sum(bool(s.get("execution_error")) for s in steps),
        "total_generated": generated,
        "generated_per_step": round(generated / total, 2),
        "prompt_per_step": round(
            statistics.mean(s["usage"]["prompt_tokens"] for s in steps), 2
        ),
        "mean_request_s": round(statistics.mean(s["request_s"] for s in steps), 2),
        "median_request_s": round(statistics.median(s["request_s"] for s in steps), 2),
    }


def check_reset(e):
    reset = e["reset"]
    digest = hashlib.sha256(e["steps"][0]["state"]["html"].encode()).hexdigest()
    if digest != reset["initial_html_sha256"]:
        raise ValueError("Initial observation differs from reset receipt")
    if (
        reset["contexts"] != 1
        or reset["pages"] != len(e["start_url"].split(" |AND| "))
        or reset["site_reset_requested"] is not False
        or not reset["browser_version"]
        or not set(reset["login_attempts"]).issubset(e["sites"])
    ):
        raise ValueError("Unexpected browser reset")


def check(e):
    if (e["kind"], e["weights"], e["settings"]["model"], e["harness"]) != (
        "episode",
        REVISION,
        MODEL,
        REV,
    ):
        raise ValueError("Wrong episode provenance")
    if not 1 <= len(e["steps"]) <= 30:
        raise ValueError("Step count outside protocol")
    check_reset(e)
    if (e["steps"][-1]["action"] == "STOP") != (e["stop"] == "exit"):
        raise ValueError("Terminal action mismatch")
    if e["stop"].startswith("Reach max steps") and len(e["steps"]) != 30:
        raise ValueError("Unexpected step limit")
    expected = e["rule_factor"]
    pair = labels(e)
    if pair:
        expected *= int(pair[0] == "correct")
    if e["score"] != expected:
        raise ValueError("Score disagrees with recorded rubric factors")


def table(folder, ids):
    rows = []
    groups = collections.defaultdict(list)
    files = {int(p.stem): p for p in folder.glob("[0-9][0-9][0-9].json")}
    if (
        len(set(ids)) != len(ids)
        or set(ids) != set(files)
        or not set(ids) <= set(range(165))
    ):
        raise ValueError("Unmatched task IDs")
    for i in ids:
        e = json.loads(files[i].read_text())
        if e["task_id"] != i:
            raise ValueError(f"Misnamed episode {i}")
        check(e)
        site = PORTS[urlsplit(e["start_url"]).port]
        for key in ("All", site, "Rules" if e["group"] == "rules" else "Semantic"):
            groups[key].append(e)
    for label, episodes in groups.items():
        rows.append(dict(group=label, **metrics(episodes)))
    if not rows:
        raise ValueError("Empty run")
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue(), json.dumps(sensitivity(groups["All"]), indent=2) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    manifest = json.loads((ROOT / "results/manifest.json").read_text())
    if not manifest["runs"]:
        raise SystemExit("No reported runs")
    for run in manifest["runs"]:
        name = run["name"]
        summary, judges = table(ROOT / "results" / name, run["ids"])
        for suffix, value in ((".csv", summary), ("-judges.json", judges)):
            output = ROOT / "tables" / (name + suffix)
            if args.write:
                output.parent.mkdir(exist_ok=True)
                output.write_text(value)
            if output.read_text() != value:
                raise SystemExit(f"Metric mismatch in {output.name}")
            print(output.name, value, sep="\n")
