"""Evaluate the unchanged order snapshot for the reconstructed trial, without a policy."""

import json
from pathlib import Path
from types import SimpleNamespace

from order_fixture import browser, db, evaluate, restore, tasks, write
from replay import CONTEXT_STOP
from study import create_stop_action


def grade(snapshot, trial, out):
    pre, post = [
        json.loads((trial / f"{key}.json").read_bytes())["state"]
        for key in ("before", "after")
    ]
    if pre != post:
        raise ValueError("Can only grade a matching final order state")
    out.mkdir()
    with restore(snapshot, "grade-2106", "retain", out) as (name, _):
        if db(name) != post:
            raise ValueError("Restored database disagrees with final read")
        with browser() as page:
            task = tasks[125]
            if task["eval"]["eval_types"] != ["program_html"]:
                raise ValueError("Expected a page-only task")
            config = out / "task.json"
            write(config, task)
            stop = create_stop_action("Early stop: " + CONTEXT_STOP)
            result = evaluate(SimpleNamespace(page=page), [{}, stop], config)
            write(out / "page-check.json", result)
        if db(name)["orders"] != post["orders"]:
            raise ValueError("Page check modified an order")
        print("Matched order database. Page-only replay score", result["score"])


if __name__ == "__main__":
    import sys
    grade(*(Path(p) for p in sys.argv[1:]))
