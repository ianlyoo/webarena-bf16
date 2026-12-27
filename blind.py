"""Select and export a mixed sample without scores, judge messages or model identity."""

import argparse
import hashlib
import json
from pathlib import Path


def rank(i):
    return hashlib.sha256(f"review-v1-{i}".encode()).digest()


def sample(episodes):
    ordered = sorted(episodes, key=rank)
    if len(ordered) < 20 or {e["score"] for e in episodes.values()} != {0, 1}:
        raise ValueError("Need at least 20 complete episodes including both outcomes")
    selected = []
    for group, quota in (("rules", 10), ("answer", 8), ("page", 2)):
        candidates = [i for i in ordered if episodes[i]["group"] == group]
        selected.extend(candidates[:quota])
    spare = [i for i in ordered if i not in selected]
    selected.extend(spare[: 20 - len(selected)])
    # If a natural sample is homogeneous, replace the last case with one of the other class.
    if len({episodes[i]["score"] for i in selected}) == 1:
        alternate = next(
            i for i in ordered if episodes[i]["score"] != episodes[selected[0]]["score"]
        )
        same_group = [
            i for i in selected if episodes[i]["group"] == episodes[alternate]["group"]
        ]
        selected.remove((same_group or selected)[-1])
        selected.append(alternate)
    return sorted(selected, key=rank)


def packet(e, rubric):
    return dict(
        task_id=e["task_id"],
        intent=e["intent"],
        rubric=rubric,
        actions=[
            {
                key: s[key]
                for key in (
                    "state",
                    "command",
                    "action",
                    "element",
                    "parse_error",
                    "execution_error",
                )
                if key in s
            }
            for s in e["steps"]
        ],
        final_state=e["final_state"],
        termination=e["stop"],
        page_evidence=e["page_evidence"],
    )


def main():
    from study import tasks, safe
    from verify import check

    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    episodes = {}
    for path in args.run.glob("[0-9][0-9][0-9].json"):
        e = json.loads(path.read_text())
        check(e)
        if e["task_id"] != int(path.stem):
            raise ValueError("Task ID mismatch")
        episodes[e["task_id"]] = e
    ids = sample(episodes)
    args.out.mkdir(parents=True, exist_ok=False)
    for i in ids:
        rubric = json.loads(safe(json.dumps(tasks[i]["eval"], ensure_ascii=False)))
        payload = packet(episodes[i], rubric)
        (args.out / f"{i:03d}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        )
    print("Review IDs", *ids)


if __name__ == "__main__":
    main()
