"""Run one preassigned trial on a new copy. A trial ID is never reused."""

import argparse
import csv
from pathlib import Path
import tempfile

from order_fixture import db, restore, write, now
from protocol import params
from study import tasks, episode

ROOT = Path(__file__).resolve().parent


def assignments(group, n):
    if group not in ("G1", "G3a", "G3b") or n not in (20, 30):
        raise ValueError("Unplanned group or size")
    if group == "G3a":
        rows = [(115, seed, "match") for seed in range(1201, 1221)]
    else:
        with (ROOT / "allocation.csv").open() as f:
            pairs = [row for row in csv.DictReader(f) if row["study"] == group]
        rows = []
        for row in pairs[: n if group == "G1" else 20]:
            if sorted([row["first"], row["second"]]) != ["clear", "retain"]:
                raise ValueError("Missing contrast")
            rows.extend(
                (int(row["lite_id"]), int(row["seed"]), row[arm])
                for arm in ("first", "second")
            )
    return [
        dict(
            study=group,
            trial=f"{group.lower()}-{seed}-{arm}",
            task_id=i,
            seed=seed,
            arm=arm,
            position=k,
        )
        for k, (i, seed, arm) in enumerate(rows, 1)
    ]


def run_trial(root, out, spec, key, endpoint, *, read_fields=None):
    trial = spec["trial"]
    out.mkdir(parents=True)
    write(out / "design.json", spec)
    with restore(root, trial, spec["arm"], out) as (name, _):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                e = episode(
                    tasks[spec["task_id"]],
                    endpoint,
                    params(spec["seed"], spec.get("thinking", False)),
                    Path(tmp),
                    checkpoint=out / "pregrade.json",
                )
                e["server_sha256"] = key
                write(out / "episode.json", e)
        finally:
            write(out / "after.json", dict(at=now(), state=db(name)))
            if read_fields is not None:
                write(out / "fields.json", read_fields(name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("group", choices=["G1", "G3a", "G3b"])
    parser.add_argument("--pairs", type=int, choices=[20, 30], required=True)
    parser.add_argument("--server-sha256", required=True)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/v1")
    parser.add_argument("--position", type=int)
    args = parser.parse_args()
    plans = assignments(args.group, args.pairs)
    if args.position is not None and not 1 <= args.position <= len(plans):
        parser.error("Position outside allocation")
    for spec in plans:
        if args.position is None or spec["position"] == args.position:
            run_trial(
                args.snapshot,
                args.out / spec["trial"],
                spec,
                args.server_sha256,
                args.endpoint,
            )
