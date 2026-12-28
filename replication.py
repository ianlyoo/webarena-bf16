"""Recreate the prespecified run order and disjoint browser queues."""

import csv
import json
from pathlib import Path


def conditions():
    return {
        **{f"base{s}": dict(seed=s, thinking=False) for s in (42, 101, 202)},
        "greedy": dict(seed=42, thinking=False, greedy=True),
    }


def schedule():
    sites = {
        "map": {"map", "wikipedia", "shopping_admin"},
        "store": {"shopping", "reddit", "gitlab"},
    }
    blocks = {key: {"joint": []} for key in sites}
    with Path(__file__).with_name("task-index.csv").open() as f:
        for task in csv.DictReader(f):
            scope = set(task["sites"].split("+"))
            (block,) = [k for k, group in sites.items() if scope <= group]
            queue = task["sites"] if len(scope) == 1 else "joint"
            blocks[block].setdefault(queue, []).append(int(task["lite_id"]))
    return blocks


if __name__ == "__main__":
    print(json.dumps(dict(conditions=conditions(), blocks=schedule()), indent=2))
