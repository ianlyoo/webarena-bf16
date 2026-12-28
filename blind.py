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


def packet_bytes(episode):
    from study import tasks, safe

    rubric = tasks[episode["task_id"]]["eval"]
    sanitized = json.loads(safe(json.dumps(rubric, ensure_ascii=False)))
    payload = packet(episode, sanitized)
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()


def check_packets(episodes, receipts):
    """Rebuild exactly the files given to the reader before the comparison."""
    expected = [
        dict(
            task_id=i,
            digest=hashlib.sha256(packet_bytes(episodes[i])).hexdigest(),
            steps=len(episodes[i]["steps"]),
        )
        for i in sample(episodes)
    ]
    if expected != receipts:
        raise ValueError("Blind packet mismatch")
    return sum(row["steps"] for row in receipts)


def main():
    from verify import DESIGN, read_run

    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    files = args.run.glob("[0-9][0-9][0-9].json")
    episodes = read_run(args.run, [int(p.stem) for p in files], DESIGN["primary"])
    ids = sample(episodes)
    args.out.mkdir(parents=True, exist_ok=False)
    for i in ids:
        (args.out / f"{i:03d}.json").write_bytes(packet_bytes(episodes[i]))
    print("Review IDs", *ids)


if __name__ == "__main__":
    main()
