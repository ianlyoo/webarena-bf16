"""Summarise complete scored trajectories and compare them to the stored report."""

import argparse
import collections
import csv
import hashlib
import io
import json
import statistics
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from blind import check_packets, sample
from check_terms import inspect as term_cues
from judge import (
    API_VERSION,
    CALLS,
    PRIMARY,
    SECONDARY,
    failure,
    prompt_digest,
    request_body,
)
from place_metrics import place_outputs, policy_route
from prepare import REV
from protocol import params
from replay import CONTEXT_STOP, check_context, replay
from serve import MODEL, REVISION
from server_record import LENGTH, validate as validate_server
from show_step import transition

ROOT = Path(__file__).resolve().parent
DESIGN = json.loads((ROOT / "design.json").read_text())
PORTS = {8082: "Shopping", 8083: "Admin", 8080: "Forum", 9001: "GitLab", 9003: "Map"}


def call_date(call):
    if call["started_utc"] is None:
        if not call.get("transport_error"):
            raise ValueError("Only a failed transport may have an unknown start")
        start, end = map(datetime.fromisoformat, call["start_window_utc"])
        if (
            end.utcoffset() != timedelta(0)
            or end <= start
            or end.date() != start.date()
        ):
            raise ValueError("Ambiguous call date")
    else:
        start = datetime.fromisoformat(call["started_utc"])
    if start.utcoffset() != timedelta(0):
        raise ValueError("Judge timestamp must be in UTC")
    return start.date().isoformat()


def labels(episode):
    if not episode["judge_messages"]:
        if episode.get("judges") or episode["group"] != "rules":
            raise ValueError("Missing semantic prompt or spurious verdict")
        return None
    if episode["group"] == "rules" or len(episode["judge_messages"]) != 1:
        raise ValueError("Unexpected semantic prompt")
    (messages,) = episode["judge_messages"]
    verdicts = {}
    for role, name in (("primary", PRIMARY), ("secondary", SECONDARY)):
        valid = []
        for call in episode.get("judges", {}).get(role, []):
            call_date(call)
            if (
                call["request"] != request_body(messages, role)
                or call["request_model"] != name
                or call["api_version"]
                != (API_VERSION if role == "primary" else "v1beta")
                or call["prompt_sha256"] != prompt_digest(messages)
            ):
                raise ValueError("Judge request or date mismatch")
            if failure(call, role) != call["failure"] or len(valid) >= CALLS[role]:
                raise ValueError("Inconsistent decision record")
            if not call["failure"]:
                if not call["usage"] or not call["model"]:
                    raise ValueError("Missing model or usage metadata")
                valid.append(call["response"].strip().lower())
        if len(valid) != CALLS[role]:
            raise ValueError("Missing valid judgements")
        verdicts[role] = valid
    return tuple(verdicts["primary"]), verdicts["secondary"][0]


def sensitivity(episodes):
    eligible = [e for e in episodes if e["group"] != "rules"]
    exact_split, binary_split, ties, exact_diff, binary_diff = [], [], [], [], []
    gains, losses, unchanged = [], [], []
    secondary = 0
    for e in eligible:
        a, b = labels(e)
        task = e["task_id"]
        if len(set(a)) > 1:
            exact_split.append(task)
        if 0 < a.count("correct") < 3:
            binary_split.append(task)
        if len(set(a)) == 3:
            ties.append(task)
        elif a.count(b) < 2:
            exact_diff.append(task)
        if (a.count("correct") >= 2) != (b == "correct"):
            binary_diff.append(task)
            if not e["rule_factor"]:
                unchanged.append(task)
            elif b == "correct":
                gains.append(task)
            else:
                losses.append(task)
        secondary += e["rule_factor"] * int(b == "correct")
    calls = {
        role: [call for e in eligible for call in e["judges"][role]] for role in CALLS
    }
    n = len(eligible)
    return {
        "eligible": n,
        "called": n,
        "call_counts": {r: len(log) for r, log in calls.items()},
        "failed_calls": {
            r: sum(bool(c["failure"]) for c in log) for r, log in calls.items()
        },
        "call_dates_utc": {
            r: sorted({call_date(c) for c in log}) for r, log in calls.items()
        },
        "request_settings": {
            r: (
                {
                    k: v
                    for k, v in log[0]["request"].items()
                    if k not in ("system", "messages", "systemInstruction", "contents")
                }
                if log
                else {}
            )
            for r, log in calls.items()
        },
        "response_models": {
            r: sorted({c["model"] for c in log if c["model"]})
            for r, log in calls.items()
        },
        "empty_page_ids": [
            e["task_id"]
            for e in eligible
            if e["group"] == "page" and e["page_evidence"] == [""]
        ],
        "primary_exact_unanimous": n - len(exact_split),
        "primary_binary_unanimous": n - len(binary_split),
        "primary_exact_split_ids": exact_split,
        "primary_binary_split_ids": binary_split,
        "no_exact_majority_ids": ties,
        "exact_comparable": n - len(ties),
        "exact_agreements": n - len(ties) - len(exact_diff),
        "binary_agreements": n - len(binary_diff),
        "exact_disagreement_ids": exact_diff,
        "binary_disagreement_ids": binary_diff,
        "secondary_gain_ids": gains,
        "secondary_loss_ids": losses,
        "unchanged_due_to_rule_ids": unchanged,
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
    reported = [
        (s["usage"].get("completion_tokens_details") or {}).get("reasoning_tokens")
        for s in steps
    ]
    covered = sum(value is not None for value in reported)
    browser = [s for s in steps if s.get("action") != "STOP"]
    measured = [s["browser_s"] for s in browser if "browser_s" in s]
    accelerators = {e.get("accelerator") for e in episodes}
    mixed = len(accelerators) > 1
    return {
        "n": n,
        "successes": successes,
        "success_pct": round(successes * 100 / n, 2),
        "steps": total,
        "steps_per_episode": round(total / n, 2),
        "exits": exits,
        "limits": limits,
        "exit_pct": round(exits * 100 / n, 2),
        "limit_pct": round(limits * 100 / n, 2),
        "other_stops": n - exits - limits,
        "parse_stops": sum(e["stop"].startswith("Failed to parse") for e in episodes),
        "repeat_stops": sum(e["stop"].startswith("Same action") for e in episodes),
        "truncated": sum(s["finish"] == "length" for s in steps),
        "episodes_with_truncation": sum(
            any(s["finish"] == "length" for s in e["steps"]) for e in episodes
        ),
        "invalid": invalid,
        "invalid_pct": round(invalid * 100 / total, 2),
        "execution_errors": sum(bool(s.get("execution_error")) for s in steps),
        "total_generated": generated,
        "reasoning_usage_steps": covered,
        "reported_reasoning_tokens": sum(reported) if covered == total else None,
        "empty_replies": sum(not (s["raw"]["content"] or "").strip() for s in steps)
        if all("raw" in s for s in steps)
        else None,
        "max_prompt_tokens": max(s["usage"]["prompt_tokens"] for s in steps),
        "max_total_tokens": max(
            s["usage"]["prompt_tokens"] + s["usage"]["completion_tokens"] for s in steps
        ),
        "generated_per_step": round(generated / total, 2),
        "prompt_per_step": round(
            statistics.mean(s["usage"]["prompt_tokens"] for s in steps), 2
        ),
        "accelerator": "Mixed" if mixed else next(iter(accelerators)),
        "mean_request_s": None
        if mixed
        else round(statistics.mean(s["request_s"] for s in steps), 2),
        "median_request_s": None
        if mixed
        else round(statistics.median(s["request_s"] for s in steps), 2),
        "browser_actions": len(browser),
        "mean_browser_s": round(statistics.mean(measured), 2)
        if measured and len(measured) == len(browser) and not mixed
        else None,
        "mean_request_and_browser_s": round(
            (sum(s["request_s"] for s in steps) + sum(measured)) / total, 2
        )
        if len(measured) == len(browser) and not mixed
        else None,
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


def expected_request(condition):
    """Only the repaired thinking condition can use the remaining context."""
    seed, thinking = condition["seed"], condition["thinking"]
    greedy = condition.get("greedy", False)
    repaired = condition.get("repaired", False)
    if type(repaired) is not bool or repaired and (thinking is not True or greedy):
        raise ValueError("Invalid repair condition")
    expected = params(seed, thinking, greedy)
    if repaired:
        expected["max_tokens"] = None
    elif expected["max_tokens"] != 2048:
        raise ValueError("Unexpected reference generation budget")
    return expected


def check_usage(usage, max_tokens):
    prompt, generated = usage["prompt_tokens"], usage["completion_tokens"]
    reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    if (
        not 0 < prompt <= LENGTH
        or generated < 0
        or (max_tokens is not None and generated > max_tokens)
        or prompt + generated > LENGTH
        or usage["total_tokens"] != prompt + generated
        or reasoning is not None
        and (type(reasoning) is not int or not 0 <= reasoning <= generated)
    ):
        raise ValueError("Token accounting disagrees with serving limits")


def check_trace(e, condition):
    if (e["kind"], e["weights"], e["settings"]["model"], e["harness"]) != (
        "episode",
        REVISION,
        MODEL,
        REV,
    ):
        raise ValueError("Wrong episode provenance")
    if e["settings"] != expected_request(condition):
        raise ValueError("Sampling settings do not match the design")
    if not 1 <= len(e["steps"]) <= 30:
        raise ValueError("Step count outside protocol")
    for step in e["steps"]:
        check_usage(step["usage"], e["settings"]["max_tokens"])
    check_reset(e)
    replay(e)
    if (e["steps"][-1]["action"] == "STOP") != (e["stop"] == "exit"):
        raise ValueError("Terminal action mismatch")
    if e["stop"] != stopping_rule(e["steps"], context=check_context(e)):
        raise ValueError("Stop reason differs from the recorded decisions")
    if e["rule_factor"] not in (0, 1) or len(e["judge_messages"]) != int(
        e["group"] != "rules"
    ):
        raise ValueError("Missing or unexpected grading input")


def check(e, condition):
    check_trace(e, condition)
    expected = e["rule_factor"]
    pair = labels(e)
    if pair:
        expected *= int(pair[0].count("correct") >= 2)
    if e["score"] != expected:
        raise ValueError("Score disagrees with recorded rubric factors")


def stopping_rule(steps, *, context=False):
    """Verify the first terminal decision, including the precedence at the limit."""
    for n, step in enumerate(steps, 1):
        last = steps[max(0, n - 5) : n]
        if step["action"] == "STOP":
            reason = "exit"
        elif n == 30:
            reason = "Reach max steps 30"
        elif n >= 5 and all(s["action"] == "NONE" for s in last):
            reason = "Failed to parse actions for 5 times"
        elif n >= 5 and len({s["raw"]["content"] or "" for s in last}) == 1:
            reason = "Same action for 5 times"
        else:
            continue
        if n != len(steps):
            raise ValueError("Decisions after termination")
        return reason
    if context:
        return CONTEXT_STOP
    raise ValueError("Episode has no terminal decision")


def task_index():
    rows = list(csv.DictReader((ROOT / "task-index.csv").read_text().splitlines()))
    if [int(r["lite_id"]) for r in rows] != list(range(165)) or len(
        {int(r["webarena_id"]) for r in rows}
    ) != len(rows):
        raise ValueError("Invalid task crosswalk")
    return rows


def primary_call_table(episodes):
    """Count primary attempts, including failed calls on unfinished episodes."""
    index = task_index()
    groups = {"All": [], **{site: [] for site in PORTS.values()}}
    for episode in episodes:
        task = episode["task_id"]
        row = index[task]
        if row["group"] != episode["group"]:
            raise ValueError(f"Unexpected rubric family on task {task}")
        if episode["group"] != "rules":
            groups[row["start_site"]].append(episode)
            groups["All"].append(episode)

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        [
            "site",
            "semantic_tasks",
            "pending",
            "calls",
            "invalid",
            "refusals",
            "model_mismatches",
            "refusal_or_mismatch",
            "affected_ids",
        ]
    )
    for site, group in groups.items():
        pending = total = invalid = refusals = mismatches = flagged = 0
        affected = set()
        for episode in group:
            valid = 0
            for call in episode.get("judges", {}).get("primary", []):
                error = failure(call, "primary")
                if (
                    call["request_model"] != PRIMARY
                    or call["request"]["model"] != PRIMARY
                    or error != call["failure"]
                    or valid >= CALLS["primary"]
                ):
                    raise ValueError("Inconsistent primary call record")
                total += 1
                valid += error is None
                invalid += error is not None
                refused = call["stop_reason"] == "refusal"
                substituted = bool(call["model"]) and call["model"] != PRIMARY
                refusals += refused
                mismatches += substituted
                if refused or substituted:
                    flagged += 1
                    affected.add(episode["task_id"])
            pending += valid < CALLS["primary"]
        writer.writerow(
            [
                site,
                len(group),
                pending,
                total,
                invalid,
                refusals,
                mismatches,
                flagged,
                " ".join(map(str, sorted(affected))),
            ]
        )
    return output.getvalue()


def check_task(e, row):
    first = e["start_url"].split(" |AND| ")[0]
    if (
        e["task_id"] != int(row["lite_id"])
        or e["old_task_id"] != int(row["webarena_id"])
        or PORTS.get(urlsplit(first).port) != row["start_site"]
        or "+".join(e["sites"]) != row["sites"]
        or "+".join(e["reset"]["login_attempts"]) != row["login_sites"]
        or e["reset"]["pages"] != int(row["pages"])
        or e["group"] != row["group"]
    ):
        raise ValueError(
            f"Episode disagrees with the released configuration for ID {row['lite_id']}"
        )


def read_run(folder, ids, condition):
    index = task_index()
    files = {int(p.stem): p for p in folder.glob("[0-9][0-9][0-9].json")}
    if (
        len(set(ids)) != len(ids)
        or set(ids) != set(files)
        or not set(ids) <= set(range(165))
    ):
        raise ValueError("Unmatched task IDs")
    episodes = {}
    for i in ids:
        e = json.loads(files[i].read_text())
        if e["task_id"] != i:
            raise ValueError(f"Misnamed episode {i}")
        check_task(e, index[i])
        check(e, condition)
        episodes[i] = e
    return episodes


def table(run):
    rows = []
    groups = collections.defaultdict(list)
    for e in run.values():
        site = PORTS[urlsplit(e["start_url"].split(" |AND| ")[0]).port]
        keys = ["All", site, "Rules" if e["group"] == "rules" else "Semantic"]
        if e.get("accelerator"):
            keys.append(e["accelerator"])
        if e["group"] in ("answer", "page"):
            keys.append(e["group"].title())
        if len(e["sites"]) > 1:
            keys.append("Multiple sites")
        for key in keys:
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


def paired(primary, variant):
    planned = DESIGN["paired_core"] + DESIGN["paired_extra"]
    if not variant or not set(variant) <= set(planned) & set(primary):
        raise ValueError("Unexpected or unmatched comparison IDs")
    ids = [i for i in planned if i in variant]
    equal, different = [], []
    for i in ids:
        for key in ("old_task_id", "intent", "group", "start_url", "sites"):
            if primary[i][key] != variant[i][key]:
                raise ValueError(f"Pair {i} differs on {key}")
        first = primary[i]["steps"][0]["messages_sha256"]
        if first == variant[i]["steps"][0]["messages_sha256"]:
            equal.append(i)
        else:
            different.append(i)
    rows = []
    for block, selected in [
        ("all", ids),
        ("core", [i for i in ids if i in DESIGN["paired_core"]]),
        ("extra", [i for i in ids if i in DESIGN["paired_extra"]]),
        ("initial_messages_equal", equal),
        ("initial_messages_different", different),
    ]:
        if not selected:
            continue
        before = metrics([primary[i] for i in selected])
        after = metrics([variant[i] for i in selected])
        gains = [i for i in selected if primary[i]["score"] < variant[i]["score"]]
        losses = [i for i in selected if primary[i]["score"] > variant[i]["score"]]
        rows.append(
            {
                "block": block,
                "ids": selected,
                "primary": before,
                "variant": after,
                "gained_ids": gains,
                "lost_ids": losses,
                "paired_change_pp": round(
                    100 * (len(gains) - len(losses)) / len(selected), 2
                ),
                "outcome_flips": len(gains) + len(losses),
            }
        )
    return {"unpaired_ids": [i for i in planned if i not in variant], "blocks": rows}


def matched_table(runs):
    """Compare all conditions on the same IDs, retaining page differences."""
    names = ("primary", "native", "repeat")
    shared = set.intersection(*(set(runs[name]) for name in names))
    output = io.StringIO()
    fields = ["lite_id", "same_initial_messages"]
    for name in names:
        fields.extend(
            f"{name}_{k}" for k in ("first_digest", "score", "decisions", "tokens")
        )
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for i in DESIGN["paired_core"] + DESIGN["paired_extra"]:
        if i not in shared:
            continue
        row = dict(lite_id=i)
        for name in names:
            episode = runs[name][i]
            steps = episode["steps"]
            row[name + "_first_digest"] = steps[0]["messages_sha256"]
            row[name + "_score"] = episode["score"]
            row[name + "_decisions"] = len(steps)
            row[name + "_tokens"] = sum(s["usage"]["completion_tokens"] for s in steps)
        row["same_initial_messages"] = int(
            len({row[name + "_first_digest"] for name in names}) == 1
        )
        writer.writerow(row)
    return output.getvalue()


def audit(runs, reading, resolutions):
    primary = runs["primary"]
    selected = sample(primary)
    votes = reading["votes"]
    if not reading["reader"].strip() or sorted(v["task_id"] for v in votes) != sorted(
        selected
    ):
        raise ValueError("Unexpected blind sample or missing reader")
    for v in votes + resolutions:
        if v["score"] not in (0, 1) or not v["reason"].strip():
            raise ValueError("Review needs a binary verdict and a reason")
    by_id = {v["task_id"]: v["score"] for v in votes}
    differences = sorted(i for i in selected if primary[i]["score"] != by_id[i])
    required = {("primary", i) for i in differences}
    for name, run in runs.items():
        for i, episode in run.items():
            pair = labels(episode)
            if pair and len(set((*pair[0], pair[1]))) > 1:
                required.add((name, i))
    settled = {(r["run"], r["task_id"]): r["score"] for r in resolutions}
    if len(settled) != len(resolutions) or settled.keys() != required:
        raise ValueError(
            f"Expected one resolution per disagreement: {sorted(required)}"
        )
    return {
        "reader": reading["reader"],
        "ids": selected,
        "n": len(selected),
        "agreements": len(selected) - len(differences),
        "disagreement_ids": differences,
        "sample_successes": sum(primary[i]["score"] for i in selected),
        "reader_successes": sum(by_id.values()),
        "resolved_sample_successes": sum(
            settled.get(("primary", i), primary[i]["score"]) for i in selected
        ),
        "resolution_ids": {
            name: sorted(i for condition, i in required if condition == name)
            for name in runs
        },
    }


def failure_sample(primary):
    failed = [i for i, e in primary.items() if e["score"] == 0]
    return sorted(
        failed, key=lambda i: hashlib.sha256(f"failure-v1-{i}".encode()).digest()
    )[:30]


def review_table(primary, notes):
    expected = failure_sample(primary)
    if sorted(note["task_id"] for note in notes) != sorted(expected):
        raise ValueError("Failure review must cover each selected ID once")
    groups = collections.defaultdict(list)
    for note in notes:
        i = note["task_id"]
        step = transition(primary[i], note["decision"])
        evidence = {
            "before": step["before"]["html"],
            "reply": step["reply"]["content"],
            "command": step["command"],
            "execution_error": step["execution_error"],
            "after": step["after"]["html"] if step["after"] else None,
        }
        quote = note["quote"]
        category = note["category"].strip()
        if not category or not note["finding"].strip():
            raise ValueError(f"Incomplete review of task {i}")
        if not quote.strip() or quote not in (evidence.get(note["field"]) or ""):
            raise ValueError(f"Review evidence missing from task {i}")
        groups[category].append(i)
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["category", "count", "task_ids"])
    for label, ids in sorted(groups.items()):
        writer.writerow([label, len(ids), " ".join(map(str, sorted(ids)))])
    return output.getvalue()


def load_runs(results):
    manifest = json.loads((results / "manifest.json").read_text())
    runs = {}
    for run in manifest["runs"]:
        name = run["name"]
        if name in runs or name not in {"primary", *DESIGN["conditions"]}:
            raise ValueError("Duplicate or unknown condition")
        condition = (
            DESIGN["primary"] if name == "primary" else DESIGN["conditions"][name]
        )
        runs[name] = read_run(results / name, run["ids"], condition)
    if not runs.get("primary"):
        raise ValueError("Missing primary run")
    exclusions = manifest.get("excluded", {})
    missing = set(range(165)) - runs["primary"].keys()
    if set(exclusions) != {str(i) for i in missing} or not all(
        isinstance(v, str) and v.strip() for v in exclusions.values()
    ):
        raise ValueError("Every missing primary task needs a reason")
    return runs


def hardware_table(runs, folder):
    records = {}
    for path in folder.glob("*.json"):
        data = path.read_bytes()
        records[hashlib.sha256(data).hexdigest()] = validate_server(json.loads(data))
    output = io.StringIO()
    writer = None
    for name, run in runs.items():
        for i, episode in run.items():
            key = episode.get("server_sha256")
            if key not in records:
                raise ValueError(f"Missing or changed server record for {name} ID {i}")
            row = dict(run=name, task_id=i, server_sha256=key, **records[key])
            episode["accelerator"] = row["device"]
            if writer is None:
                writer = csv.DictWriter(
                    output, fieldnames=row.keys(), lineterminator="\n"
                )
                writer.writeheader()
            writer.writerow(row)
    return output.getvalue()


def episode_table(runs):
    """Keep the acquisition phase separate from the set used for analysis."""
    from sequence import plan

    from source_map import published

    revisions = published()
    planned = [(phase, i) for phase, i, _ in plan() if phase != "pilot"]
    rows = []
    for folder, episodes in runs.items():
        for i, e in episodes.items():
            phase = folder
            if folder == "originals":
                phase = "primary"
            elif folder == "primary" and i in runs.get("originals", {}):
                phase = "isolated"
            m = metrics([e])
            port = urlsplit(e["start_url"].split(" |AND| ")[0]).port
            rows.append(
                dict(
                    planned_position=planned.index((phase, i)) + 1,
                    reset_utc=e["reset"]["at_utc"],
                    phase=phase,
                    result_set=folder,
                    lite_id=i,
                    webarena_id=e["old_task_id"],
                    start_site=PORTS[port],
                    rubric=e["group"],
                    score=e["score"],
                    stop=e["stop"],
                    decisions=m["steps"],
                    invalid=m["invalid"],
                    execution_errors=m["execution_errors"],
                    length_stops=m["truncated"],
                    prompt_tokens=sum(s["usage"]["prompt_tokens"] for s in e["steps"]),
                    completion_tokens=m["total_generated"],
                    reported_reasoning_tokens=m["reported_reasoning_tokens"],
                    empty_replies=m["empty_replies"],
                    accelerator=e["accelerator"],
                    mean_request_s=m["mean_request_s"],
                    mean_request_and_browser_s=m["mean_request_and_browser_s"],
                    runner_commit=revisions[e["runner_commit"]],
                    record=f"{folder}/{i:03d}.json",
                )
            )
    rows.sort(key=lambda r: datetime.fromisoformat(r["reset_utc"]))
    positions = [r["planned_position"] for r in rows]
    if positions != sorted(set(positions)):
        raise ValueError("Reset times disagree with the declared sequence")
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def interrupted_attempt(record, episode, original_commit):
    """Compare dispatch receipts without attributing an outcome to a failed run."""
    check = record["check"]
    if record["task_id"] == 96:
        writes = {
            "notes_created": check["notes_created"],
            "graphql_post_count": len(check["graphql_writes"]),
            "graphql_write_count": sum(check["graphql_writes"]),
        }
    elif record["task_id"] == 135:
        writes = {
            "submissions_created": check["submissions_created"],
            "comments_created": check["comments_created"],
        }
    else:
        raise ValueError("Unknown interrupted attempt")
    times = [
        datetime.fromisoformat(t)
        for t in [
            check["start_utc"],
            record["start"],
            record["end"],
            check["end_utc"],
            check.get("observed_utc", check["end_utc"]),
            episode["reset"]["at_utc"],
        ]
    ]
    if (
        times != sorted(times)
        or record["task_id"] != episode["task_id"]
        or record["condition"] != "primary"
        or record["runner_commit"] != original_commit
        or record["retry_commit"] != episode["runner_commit"]
        or record["server"] != episode["server_sha256"]
        or not record["dispatches"]
        or any(n != 0 for k, n in writes.items() if k != "graphql_post_count")
    ):
        raise ValueError("Inconsistent interrupted attempt")
    original, retry = record["dispatches"], episode["steps"]
    return {
        "task_id": record["task_id"],
        "unscored_decisions": len(original),
        "retry_decisions": len(retry),
        "matching_digest_count": sum(
            a["messages_sha256"] == b["messages_sha256"]
            for a, b in zip(original, retry)
        ),
        "same_input_sequence": [s["messages_sha256"] for s in original]
        == [s["messages_sha256"] for s in retry],
        "same_usage_sequence": [s["usage"] for s in original]
        == [s["usage"] for s in retry],
        "unscored_prompt_tokens": sum(s["usage"]["prompt_tokens"] for s in original),
        "unscored_completion_tokens": sum(
            s["usage"]["completion_tokens"] for s in original
        ),
        **writes,
        "retry_score": episode["score"],
    }


def replay_coverage(run, state, answers, semantic):
    """Check every required grading input, including cases with two checks."""
    index = task_index()
    expected = {
        "state": {
            i
            for i in run
            if {"program_html", "url_match"} & set(index[i]["evaluator"].split("+"))
        },
        "answer_local": {
            i
            for i in run
            if index[i]["group"] == "rules" and index[i]["evaluator"] == "string_match"
        },
        "answer_semantic": {i for i in run if index[i]["group"] == "answer"},
    }
    for key, report in zip(expected, [state, answers, semantic]):
        seen = sorted(t["task_id"] for t in report["tasks"])
        if seen != sorted(expected[key]) or len(seen) != report["eligible"]:
            raise ValueError(f"Replay coverage mismatch for {key}")
    covered = set().union(*expected.values())
    if covered != set(run):
        raise ValueError("Task without a replayed rubric")
    return {
        **{k: len(v) for k, v in expected.items()},
        "both": sorted(expected["state"] & expected["answer_semantic"]),
        "unique": len(covered),
    }


def outputs(results):
    from answer_replay import (
        action_examples,
        answer_replay,
        parser_report,
        semantic_answers,
        state_replay,
    )
    from browser_scope import admin_reset, comparison, navigation_report
    from forum_state import forum_case
    from order_state import (
        cart_case,
        draft_case,
        order_case,
        order_filter,
        review_counts,
    )
    from outcome_figure import outcomes
    from release_pages import check_pages
    from study import URLS

    runs = load_runs(results)
    scope_path = results / "browser-change.json"
    change = json.loads(scope_path.read_text()) if scope_path.exists() else None
    revisions = {}
    if change:
        for task_id, affected in [(96, [96]), (135, range(135, 141))]:
            if task_id not in runs["primary"]:
                continue
            filename = f"interrupted-{task_id:03d}.json"
            record = json.loads((results / filename).read_text())
            report = interrupted_attempt(
                record, runs["primary"][task_id], change["runner_commit"]
            )
            for task in affected:
                revisions[("primary", task)] = record["retry_commit"]
            yield filename, json.dumps(report, indent=2) + "\n"
        runs["originals"] = read_run(
            results / "originals", change["replacement_ids"], DESIGN["primary"]
        )
        outcome = comparison(runs["primary"], runs["originals"], URLS.values(), change)
        outcome["admin_reset"] = admin_reset(
            json.loads((results / "admin-reset.json").read_text()),
            runs["primary"],
            runs["originals"],
        )
        yield "isolation.json", json.dumps(outcome, indent=2) + "\n"
    yield "hardware.csv", hardware_table(runs, results / "servers")
    yield "episodes.csv", episode_table(runs)
    counts, figure = outcomes(runs["primary"])
    yield "outcomes.csv", counts
    yield "outcomes.svg", figure
    forum = [
        forum_case(runs["primary"][i])
        for i in (133, 137, 139, 140, 141)
        if i in runs["primary"]
    ]
    if forum:
        yield "forum-state.json", json.dumps(forum, indent=2, ensure_ascii=False) + "\n"
    if 123 in runs["primary"]:
        yield (
            "draft-state.json",
            json.dumps(draft_case(runs["primary"][123]), indent=2) + "\n",
        )
    if 103 in runs["primary"]:
        observed_cart = cart_case(runs["primary"][103], runs["primary"].get(104))
        yield (
            "cart-state.json",
            json.dumps(observed_cart, indent=2) + "\n",
        )
    if {110, 115} <= runs["primary"].keys():
        yield (
            "order-state.json",
            json.dumps(order_case(runs["primary"]), indent=2) + "\n",
        )
    from grader_audit import audit as grader_audit

    readers = grader_audit(runs["primary"], results / "reader")
    yield from readers.items()
    from exit_probe import plan as exit_plan, outputs as probe_outputs

    yield "exit-plan.csv", exit_plan(runs["primary"])
    if (results / "exit-probe").is_dir():
        yield from probe_outputs(
            results / "exit-probe", runs["primary"], readers["reader-audit.csv"]
        )
    from order_views import historical_outputs
    yield from historical_outputs(runs["primary"])
    from fixture_evidence import outputs as fixture_outputs
    yield from fixture_outputs(results/"fixture",runs["primary"][115])
    reading = json.loads((results / "blind-votes.json").read_text())
    resolutions = json.loads((results / "resolutions.json").read_text())
    reviewed = audit(runs, reading, resolutions)
    reviewed["decisions"] = check_packets(
        runs["primary"], json.loads((results / "blind-inputs.json").read_text())
    )
    yield "audit.json", json.dumps(reviewed, indent=2) + "\n"
    if failure_sample(runs["primary"]):
        notes = json.loads((results / "failure-review.json").read_text())
        yield "failure-review.csv", review_table(runs["primary"], notes)
    for name, run in runs.items():
        for episode in run.values():
            check_pages(episode)
        summary, judges = table(run)
        navigation = navigation_report(run, URLS.values(), change)
        if name != "originals" and navigation["external_ids"]:
            raise ValueError(f"Check outside documents in {name}")
        if change:
            for i, e in run.items():
                key = (
                    "filter"
                    if i in navigation["started_before_change"]
                    else "filter_and_browser"
                )
                if (e["runner_commit"], e["navigation_policy"]) != (
                    revisions.get((name, i), change["runner_commit"]),
                    key,
                ):
                    raise ValueError(f"Runner provenance mismatch in {name} ID {i}")
        yield name + "-navigation.json", json.dumps(navigation, indent=2) + "\n"
        yield name + "-parser.json", json.dumps(parser_report(run), indent=2) + "\n"
        yield name + "-action-examples.csv", action_examples(run)
        state, answers, semantic = (
            state_replay(run),
            answer_replay(run),
            semantic_answers(run),
        )
        coverage = replay_coverage(run, state, answers, semantic)
        yield name + "-coverage.json", json.dumps(coverage, indent=2) + "\n"
        yield name + "-state.json", json.dumps(state, indent=2) + "\n"
        if 69 in run:
            yield (
                name + "-route-069.json",
                json.dumps(policy_route(run[69], results / "environment"), indent=2)
                + "\n",
            )
        yield name + "-answers.json", json.dumps(answers, indent=2) + "\n"
        yield (
            name + "-answer-sources.json",
            json.dumps(semantic, indent=2) + "\n",
        )
        yield name + ".csv", summary
        yield name + "-judges.json", judges
        yield name + "-judge-calls.csv", primary_call_table(run.values())
        if name in DESIGN["conditions"]:
            comparison = paired(runs["primary"], run)
            yield name + "-paired.json", json.dumps(comparison, indent=2) + "\n"
    if {"native", "repeat"} <= runs.keys():
        yield "matched.csv", matched_table(runs)
        if all(17 in runs[k] for k in ("primary", "native", "repeat")):
            yield "review-counts.json", json.dumps(review_counts(runs), indent=2) + "\n"
        if 48 in runs["native"]:
            yield "order-filter.json", json.dumps(order_filter(runs), indent=2) + "\n"
        if {73, 87} <= runs["native"].keys():
            from comparison_cases import gain_cases

            gains = gain_cases(runs["primary"], runs["native"])
            yield (
                "thinking-gains.json",
                json.dumps(gains, indent=2, ensure_ascii=False) + "\n",
            )
    if (results / "replication").is_dir():
        from repeated_runs import outputs as repeat_outputs

        yield from repeat_outputs(results / "replication", runs["primary"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--places-only", action="store_true")
    mode.add_argument("--probes-only", action="store_true")
    mode.add_argument("--review-ids", action="store_true")
    mode.add_argument("--judge-status", type=Path, metavar="RUN")
    args = parser.parse_args()
    results = ROOT / "results"
    if args.judge_status:
        files = sorted(args.judge_status.glob("[0-9][0-9][0-9].json"))
        if not files:
            parser.error("No episodes in the specified folder")
        print(primary_call_table(json.loads(p.read_text()) for p in files), end="")
        raise SystemExit
    if args.review_ids:
        print(*failure_sample(load_runs(results)["primary"]))
        raise SystemExit
    generated = place_outputs(results / "environment")
    if not args.places_only:
        control = json.loads((results / "environment/term-scroll.json").read_text())
        generated["term-scroll.json"] = json.dumps(term_cues(control), indent=2) + "\n"
    if not args.places_only and not args.probes_only:
        from evaluation_text import section
        from study_section import section as earlier

        generated["raw-files.sha256"] = "".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(ROOT).as_posix()}\n"
            for path in sorted(results.rglob("*"))
            if path.is_file()
        )
        generated.update(outputs(results))
        from order_records import outputs as order_outputs

        pairs = json.loads(generated["fixture.json"])["pairs"]
        generated.update(order_outputs(results / "order-trials", pairs))
        if (results / "confirmation").is_dir():
            from confirmation_records import outputs as confirmation_outputs

            generated.update(confirmation_outputs(results))
        if (results / "matched").is_dir():
            from matched_runs import outputs as matched_outputs

            generated.update(matched_outputs(results / "matched"))
        if (results / "repair").is_dir():
            from repair_runs import outputs as repair_outputs

            generated.update(repair_outputs(results))
        generated["earlier-runs.md"] = earlier(generated, results)
        generated["section.md"] = section(generated, results)
        # Keep the study headline identical in both reading paths.
        readme = (ROOT / "README.md").read_text().split("\n\n", 2)
        readme[1] = generated["section.md"].split("\n\n", 2)[1]
        generated["README.md"] = "\n\n".join(readme)
    for name, value in generated.items():
        if name in {"section.md", "earlier-runs.md", "README.md"}:
            output = ROOT / name
        else:
            output = ROOT / ("figures" if name.endswith(".svg") else "tables") / name
        if args.write:
            output.parent.mkdir(exist_ok=True)
            output.write_text(value)
        if output.read_text() != value:
            raise SystemExit(f"Metric mismatch in {output.name}")
        print("Verified", output.name)
