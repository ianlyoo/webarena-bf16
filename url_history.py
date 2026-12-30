"""Post hoc diagnostic for tasks whose only scoring criterion is the final URL."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory


def observations(group, mode, seed):
    """Check the saved URL after k decisions. The initial view has k = 0."""
    from study import evaluator_router, helper_functions, tasks

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "task.json"
        for i, episode in sorted(group.items()):
            task = tasks[i]
            if task["eval"]["eval_types"] != ["url_match"]:
                continue
            path.write_text(json.dumps(task))
            judge = evaluator_router(path)
            steps = episode["steps"]
            states = [s["state"] for s in steps] + [episode["final_state"]]
            matched = []
            for k, state in enumerate(states):
                page = helper_functions.PseudoPage(None, state["url"])
                if judge(trajectory=[], config_file=path, page=page):
                    matched.append(k)
            final = int(len(steps) in matched)
            if final != episode["score"]:
                raise ValueError("Terminal URL differs from the original grade")
            tail = steps[matched[0] :] if matched else []
            yield dict(
                lite_id=i,
                arm=mode,
                seed=seed,
                decisions=len(steps),
                stop=episode["stop"],
                matched_after=" ".join(map(str, matched)),
                first_match_after=matched[0] if matched else "",
                ever_matched=int(bool(matched)),
                credit=final,
                lost_by_end=int(bool(matched) and not final),
                decisions_after_first=len(tail) if matched else "",
                rejected_after_first=sum(bool(s["parse_error"]) for s in tail) if matched else "",
            )


def summary(rows):
    for arm in ("off", "on"):
        for seed in (42, 43, 44, "All"):
            group = [r for r in rows if r["arm"] == arm and seed in (r["seed"], "All")]
            if group:
                yield dict(
                    arm=arm,
                    seed=seed,
                    episodes=len(group),
                    initial_matches=sum(r["first_match_after"] == 0 for r in group),
                    ever_matched=sum(r["ever_matched"] for r in group),
                    lost_by_end=sum(r["lost_by_end"] for r in group),
                    credited=sum(r["credit"] for r in group),
                    credited_without_exit=sum(r["credit"] and r["stop"] != "exit" for r in group),
                )
