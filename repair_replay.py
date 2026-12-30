"""Reconstruct the affected prefixes and the exact scope of the browser comparison."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from confirmation_records import csv_text
from repair import build
from replication import conditions


def recorded(results, cohort=False):
    """Run the patched parser in isolation. Only original replies enter the replay."""
    with TemporaryDirectory() as tmp:
        dst = Path(tmp) / "runner"
        build(dst)
        out = Path(tmp) / "replay.json"
        args = [sys.executable, str(dst / "repair_replay.py"), str(results.resolve()), str(out)]
        if cohort:
            args.append("--cohort")
        subprocess.run(args, cwd=dst, check=True)
        return json.loads(out.read_text())


def summarize(rows):
    """Use episode unions for the ceiling on direct exposure at observed prefixes."""
    runs = tuple(conditions())
    keys = {(r["run"], r["lite_id"], r["step"]) for r in rows}
    if len(keys) != len(rows) or any(
        run not in runs or i not in range(165) or step not in range(1, 31)
        for run, i, step in keys
    ):
        raise ValueError("Unexpected replay decision")
    for name in (*runs, "All"):
        selected = [r for r in rows if name in (r["run"], "All")]
        affected = [r for r in selected if r["cause"] != "still_rejected"]
        for label in ("go_back", "go_forward", "wait", "right_click", "page_focus",
                      "exit", "length", "still_rejected", "exposed", "all"):
            group = (affected if label == "exposed" else selected if label == "all"
                     else [r for r in selected if r["cause"] == label])
            yield dict(run=name, cause=label, decisions=len(group),
                       episodes=len({(r["run"], r["lite_id"]) for r in group}),
                       tasks=len({r["lite_id"] for r in group}))


def exit_checks(results, corpus, decisions):
    """Check the first recovered answer per episode against local text rules only.

    This post hoc check uses the stored prefix. It neither simulates later
    actions nor changes the grade. A blank indicates an untested predicate.
    """
    from answer_replay import score_answer
    from exit_cohort import literal_exit
    from study import create_stop_action, tasks

    changed, seen = set(), set()
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "task.json"
        for row in decisions:
            run, i = row["run"], row["lite_id"]
            key = (run, i)
            if row["cause"] != "exit":
                if row["cause"] != "still_rejected":
                    changed.add(key)
                continue
            if key in seen:
                continue
            episode = json.loads((results / corpus / run / f"{i:03d}.json").read_bytes())
            step = episode["steps"][row["step"] - 1]
            answer = literal_exit(step["command"])
            if answer is None:
                changed.add(key)
                continue
            seen.add(key)
            task = tasks[i]
            rubric = task["eval"]
            match = None
            if (rubric["eval_types"] == ["string_match"]
                    and set(rubric["reference_answers"]) == {"must_include"}):
                path.write_text(json.dumps(task))
                match = score_answer(path, create_stop_action(answer))
            yield dict(
                corpus=corpus, run=run, lite_id=i, step=row["step"],
                prior_change_or_cut=int(key in changed),
                predicates=" ".join(rubric["eval_types"]),
                literal_match=match, recorded_credit=episode["score"],
            )


def replay_outputs(results, design):
    data = recorded(results, cohort=design == "cohort")
    decisions = data["decisions"]
    yield "e2-replay.csv", csv_text(decisions)
    yield "e2-reach.csv", csv_text(list(summarize(decisions)))
    # Descriptive follow-up only. These rows never select the intervention sample.
    yield "e2-matched-replay.csv", csv_text(data["matched"])
    yield "e2-exit-checks.csv", csv_text([
        *exit_checks(results, "replication", decisions),
        *exit_checks(results, "matched", data["matched"]),
    ])
    if design == "cohort":
        enrollment = csv_text(data["exits"])
        if enrollment.encode() != Path(__file__).with_name("exit-cohort.csv").read_bytes():
            raise ValueError("Registered cohort differs from the complete eligibility replay")
        return sorted({r["lite_id"] for r in data["exits"]})
    if design != "full":
        raise ValueError("Unknown repair experiment")
    return list(range(165))


if __name__ == "__main__":
    from action_replay import decisions
    from exit_cohort import eligible, membership
    from matched_runs import ORDER
    from protocol import params
    from study import prompt, parse

    if params(42, True)["max_tokens"] is not None:
        raise ValueError("Isolated patched parser required")
    src = Path(sys.argv[1])
    data = dict(decisions=list(decisions(src / "replication")))
    data["matched"] = list(decisions(src / "matched", ORDER, diagnostic=True))
    if sys.argv[3:] == ["--cohort"]:
        data["exits"] = list(eligible(membership(src), prompt(), parse))
    Path(sys.argv[2]).write_text(json.dumps(data))
