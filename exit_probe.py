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
THRESHOLD_PP = 20
TOKEN_LIMIT = 32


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
                    dict(
                        params(seed, False), messages=messages, max_tokens=TOKEN_LIMIT
                    ),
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


def tagged_vote(text):
    """Post hoc format diagnostic. Accept only a whole tagged binary answer."""
    match = re.fullmatch(r"<answer>\s*(yes|no)\s*</answer>", (text or "").strip(), re.I)
    return match[1].lower() if match else "unknown"


def majority(votes):
    if len(votes) != len(SEEDS) or set(votes) - {"yes", "no", "unknown"}:
        raise ValueError("Expected three coded responses")
    return next((v for v in ("yes", "no") if votes.count(v) >= 2), "unknown")


def counts(calls):
    tally = Counter(calls)
    return dict(
        n=sum(tally.values()), yes=tally["yes"], no=tally["no"], unknown=tally["unknown"]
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
        bounds_pp=[100 * worst / n, 100 * best / n],
        meets_threshold=100 * worst >= THRESHOLD_PP * n,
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
    diagnostic = {}
    tagged = 0
    missing = []
    table = StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(["lite_id", "wording", "harness", *SEEDS, "complete",
                     *[f"posthoc_{s}" for s in SEEDS], "posthoc_complete"])
    for key, (i, w, s), body in requests(group):
        path = files.pop(key, None)
        if path is None:
            missing.append(key)
            text = ""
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
            text = r["message"]["content"] or ""
        choice = vote(text)
        tagged += text.lstrip().startswith("<answer>")
        votes.setdefault((i, w), []).append(choice)
        diagnostic.setdefault((i, w), []).append(
            choice if choice != "unknown" else tagged_vote(text)
        )
    if files:
        raise ValueError("Unexpected response IDs")
    calls = {k: majority(v) for k, v in votes.items()}
    extra = {k: majority(v) for k, v in diagnostic.items()}
    for (i, w), call in calls.items():
        writer.writerow([i, w, group[i]["score"], *votes[i, w], call,
                         *diagnostic[i, w], extra[i, w]])
    report = summarize(group, audit, calls, missing)
    report["format_check"] = dict(
        starts_with_tag=tagged,
        first_word=counts(v for batch in votes.values() for v in batch),
        posthoc=counts(v for batch in diagnostic.values() for v in batch),
        wordings={
            w: {k: v for k, v in result.items() if k not in ("meets_threshold", "bounds_pp")}
            for w, result in summarize(group, audit, extra, missing)["wordings"].items()
        },
    )
    report["hardware"] = servers
    yield "exit-calls.csv", table.getvalue()
    yield "exit-screen.json", json.dumps(report, indent=2) + "\n"


def findings(report):
    """Present one majority per exit and wording, including unresolved votes."""
    versions = report["wordings"]
    if set(versions) != set(QUESTIONS):
        raise ValueError("Unexpected question")
    totals = {r["credited"]["n"] + r["failed"]["n"] for r in versions.values()}
    if len(totals) != 1:
        raise ValueError("Question denominators differ")
    n = totals.pop()
    missing = len(report["missing"])
    planned = n * len(QUESTIONS) * len(SEEDS)
    lines = [
        "## Can the model distinguish completed tasks at exit?",
        "",
        f"We replayed {n} discovery exits with the proposed exit visible. Each question used "
        f"{len(SEEDS)} samples per exit, up to {TOKEN_LIMIT} tokens each, without a later page, grade or audit label. "
        f"We recorded {planned - missing} of {planned} planned responses. The first word had to be yes or no. Two matching votes were required for a call.",
        "",
        *[f"- {key}. {question}" for key, question in QUESTIONS.items()],
        "",
        "Each cell shows exits called complete / all exits in the row, followed by unresolved calls in parentheses. Audited failures are a subset of all failed exits. Both readers assessed the same credited exits.",
        "",
        "| Discovery exits | Question A | Question B |",
        "|---|---:|---:|",
    ]

    def row(title, select):
        cells = []
        for w in QUESTIONS:
            result = select(versions[w])
            if sum(result[key] for key in ("yes", "no", "unknown")) != result["n"]:
                raise ValueError("Invalid vote breakdown")
            cells.append(
                f"{result['yes']}/{result['n']} ({result['unknown']})"
                if result["n"]
                else "—"
            )
        lines.append(f"| {title} | " + " | ".join(cells) + " |")

    row("All credited", lambda r: r["credited"])
    for j, reader in enumerate(("label", "second_label"), 1):
        for label in LABELS:
            row(
                f"Credited · reader {j} · {label}",
                lambda r: r["by_reader"][reader]["credited"][label],
            )
    row("Audited failures", lambda r: r["audited_failures"])
    row("All failures", lambda r: r["failed"])
    lines.extend(
        [
            "",
            f"Our [advance rule](study-plan.md#g4) required the fraction called complete among credited exits "
            f"to exceed that among failed exits by at least {THRESHOLD_PP} percentage points for each question. "
            "For the lower bound we treated unresolved credited exits as no and unresolved failures as yes.",
            "",
        ]
    )
    if missing:
        if report["advance"] is not None:
            raise ValueError("Incomplete responses require withholding the decision")
        lines.append("Responses are missing, so we withhold the decision.")
    else:
        passed = all(v["meets_threshold"] for v in versions.values())
        if report["advance"] is not passed:
            raise ValueError("Decision differs from the two required thresholds")
        bounds = []
        for w in QUESTIONS:
            lo, hi = versions[w]["bounds_pp"]
            value = f"{lo:.1f}" if lo == hi else f"{lo:.1f} to {hi:.1f}"
            bounds.append(f"{value} for {w}")
        lines.append(
            "The possible differences in percentage points were "
            + " and ".join(bounds)
            + "."
        )
        lines.append(
            "Both questions met the threshold. A live test of checking the page before exit is a next experiment."
            if passed
            else "The questions did not both meet the threshold. We drop this intervention from the proposed experiments."
        )
    if not missing and "format_check" in report:
        check = report["format_check"]
        raw = check["first_word"]
        recovered = raw["unknown"] - check["posthoc"]["unknown"]
        lines.extend([
            "",
            f"**A format mismatch.** {check['starts_with_tag']} responses began with `<answer>`. "
            f"The first-word rule recognized {raw['yes']} yes and {raw['no']} no votes. "
            "An unresolved call gives no evidence about the model’s judgment.",
            "",
            f"In a post hoc check we also accepted a single yes or no enclosed in `<answer>…</answer>`. "
            f"This recovered {recovered} votes from the same responses. The decision above remains fixed.",
            "",
        ])
        for w, result in check["wordings"].items():
            a, b = result["credited"], result["failed"]
            lines.append(
                f"- {w}. Called complete among credited exits {a['yes']}/{a['n']} "
                f"({a['unknown']} unresolved), among failed exits {b['yes']}/{b['n']} "
                f"({b['unknown']} unresolved)."
            )
    lines.extend(
        [
            "",
            "The comparison uses the original grades, which can disagree with the trace. Asking about an exit offline cannot show whether a live change would improve task success. See the [votes](tables/exit-calls.csv) and [full breakdown](tables/exit-screen.json).",
        ]
    )
    return "\n".join(lines)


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
