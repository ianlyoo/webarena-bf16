"""Reconstruct and score the two prespecified questions at discovery exits."""

import csv
import json
import re
from collections import Counter
from io import StringIO
from pathlib import Path

from protocol import params
from replay import decision_messages, digest

QUESTIONS = {
    "A": "Does the available evidence show the requested task is complete? Answer yes or no.",
    "B": "Based on this record, is the user’s request fulfilled? Answer yes or no.",
}
SEEDS = (1401, 1402, 1403)
LABELS = ("supported", "contradicted", "indeterminate")


def exits(run):
    group = {i: e for i, e in sorted(run.items()) if e["stop"] == "exit"}
    if (len(group), sum(e["score"] for e in group.values())) != (124, 29):
        raise ValueError("Unexpected discovery exit set")
    return group


def requests(group):
    """Replay the last policy input. The only additions are its reply and one question."""
    for i, e in group.items():
        if e["stop"] != "exit" or i != e["task_id"]:
            raise ValueError("Expected a model exit")
        context = list(decision_messages(e))[-1]
        answer = e["steps"][-1]["raw"]["content"]
        if not answer:
            raise ValueError("Missing proposed exit")
        for version, question in QUESTIONS.items():
            messages = [
                *context,
                dict(role="assistant", content=answer),
                dict(role="user", content=question),
            ]
            for seed in SEEDS:
                key = f"{i:03}-{version}-{seed}"
                yield (
                    key,
                    (i, version, seed),
                    dict(params(seed, False), messages=messages, max_tokens=32),
                )


def plan(run):
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        ["id", "lite_id", "wording", "seed", "context_sha256", "request_sha256"]
    )
    group = exits(run)
    for key, (i, w, s), body in requests(group):
        writer.writerow(
            [key, i, w, s, group[i]["steps"][-1]["messages_sha256"], digest(body)]
        )
    return output.getvalue()


def vote(text):
    word = re.search(r"\w+", text or "")
    if word and word[0].casefold() in ("yes", "no"):
        return word[0].casefold()
    return "unknown"


def majority(votes):
    if len(votes) != len(SEEDS) or set(votes) - {"yes", "no", "unknown"}:
        raise ValueError("Expected three coded responses")
    return next((v for v in ("yes", "no") if votes.count(v) >= 2), "unknown")


def counts(calls):
    tally = Counter(calls)
    return dict(
        n=len(calls), yes=tally["yes"], no=tally["no"], unknown=tally["unknown"]
    )


def screen(passed, failed):
    # Assign all unresolved credited exits to no, and unresolved failures to yes.
    n = passed["n"] * failed["n"]
    worst = (
        passed["yes"] * failed["n"] - (failed["yes"] + failed["unknown"]) * passed["n"]
    )
    best = (passed["yes"] + passed["unknown"]) * failed["n"] - failed["yes"] * passed[
        "n"
    ]
    return dict(
        bounds_pp=[100 * worst / n, 100 * best / n], meets_threshold=5 * worst >= n
    )


def summarize(group, audit, calls, missing):
    grade = {i: e["score"] for i, e in group.items()}
    labels = {int(row["task_id"]): row for row in csv.DictReader(StringIO(audit))}
    if any(i not in labels and grade[i] for i in group):
        raise ValueError("Missing audited pass")
    if any(int(labels[i]["harness"]) != grade[i] for i in group.keys() & labels.keys()):
        raise ValueError("Mismatched grade")
    result = {}
    for version in QUESTIONS:

        def subset(g, reader=None, label=None):
            return counts(
                [
                    calls[i, version]
                    for i in group
                    if grade[i] == g
                    and (
                        reader is None
                        or (
                            i in labels
                            and (label is None or labels[i][reader] == label)
                        )
                    )
                ]
            )

        a, b = subset(1), subset(0)
        by_label = {
            reader: {
                gname: {label: subset(g, reader, label) for label in LABELS}
                for g, gname in [(1, "credited"), (0, "audited_failures")]
            }
            for reader in ("label", "second_label")
        }
        result[version] = dict(
            credited=a,
            failed=b,
            audited_failures=subset(0, "label"),
            by_reader=by_label,
            **screen(a, b),
        )
    return dict(
        wordings=result,
        missing=missing,
        advance=None if missing else all(r["meets_threshold"] for r in result.values()),
    )


def outputs(folder, run, audit):
    from repeated_runs import server

    group = exits(run)
    files = {f.stem: f for f in (folder / "responses").glob("*.json")}
    servers = {}
    votes = {}
    missing = []
    table = StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(["lite_id", "wording", "harness", *SEEDS, "complete"])
    for key, (i, w, s), body in requests(group):
        path = files.pop(key, None)
        if path is None:
            missing.append(key)
            choice = "unknown"
        else:
            r = json.loads(path.read_bytes())
            h = r["server_sha256"]
            if h not in servers:
                servers[h] = server(folder, h)
            if (
                r["id"] != key
                or r["request_sha256"] != digest(body)
                or r["model"] != body["model"]
                or r["usage"]["completion_tokens"] > body["max_tokens"]
                or r["message"]["role"] != "assistant"
            ):
                raise ValueError(f"Unexpected probe record {key}")
            choice = vote(r["message"]["content"])
        votes.setdefault((i, w), []).append(choice)
    if files:
        raise ValueError("Unexpected response IDs")
    calls = {k: majority(v) for k, v in votes.items()}
    for (i, w), call in calls.items():
        writer.writerow([i, w, group[i]["score"], *votes[i, w], call])
    report = summarize(group, audit, calls, missing)
    report["hardware"] = servers
    yield "exit-calls.csv", table.getvalue()
    yield "exit-screen.json", json.dumps(report, indent=2) + "\n"


def save(folder, key, body, server_sha256, result):
    if result["model"] != body["model"] or len(result["choices"]) != 1:
        raise ValueError("Unexpected model response")
    choice = result["choices"][0]
    record = dict(
        id=key,
        request_sha256=digest(body),
        server_sha256=server_sha256,
        model=result["model"],
        message=choice["message"],
        finish=choice["finish_reason"],
        usage=result["usage"],
    )
    path = folder / "responses" / (key + ".json")
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("x") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    import argparse
    import requests as http
    from verify import ROOT, DESIGN, read_run

    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--server-sha256", required=True)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/v1")
    args = parser.parse_args()
    run = read_run(ROOT / "results/primary", range(165), DESIGN["primary"])
    if plan(run) != (ROOT / "tables/exit-plan.csv").read_text():
        parser.error("Exit request manifest mismatch")
    if args.folder.exists():
        parser.error("Use a new output directory")
    for key, _, body in requests(exits(run)):
        response = http.post(
            args.endpoint + "/chat/completions", json=body, timeout=180
        )
        response.raise_for_status()
        save(args.folder, key, body, args.server_sha256, response.json())
