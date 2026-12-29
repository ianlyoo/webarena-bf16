"""Replay stored replies without rerunning the browser or changing their grades."""

from collections import Counter
from pathlib import Path
import csv
import json
import sys
from study import parse, prompt


def decisions(root):
    template = prompt()
    for run in ("suite42", "suite43", "suite44", "thinking42"):
        for task in range(165):
            episode = json.loads((root / run / f"{task:03d}.json").read_bytes())
            for step, s in enumerate(episode["steps"], 1):
                action, _, err = parse(template, s["raw"]["content"] or "")
                repaired = action["action_type"].name
                if not s["parse_error"] and s["finish"] != "length":
                    if (
                        err
                        or repaired != s["action"]
                        or action["element_id"] != s["element"]
                    ):
                        raise ValueError(
                            f"Accepted action changed at {run}/{task}/{step}"
                        )
                    continue
                if s["finish"] == "length":
                    cause = "length"
                elif err:
                    cause = "still_rejected"
                elif repaired == "STOP":
                    cause = "exit"
                else:
                    cause = repaired.lower()
                yield dict(
                    run=run,
                    lite_id=task,
                    step=step,
                    cause=cause,
                    original=s["action"],
                    replay=repaired,
                    error=err or "",
                )


if __name__ == "__main__":
    rows = list(decisions(Path(sys.argv[1])))
    with Path(sys.argv[2]).open("w") as f:
        writer = csv.DictWriter(f, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), Counter(r["cause"] for r in rows))
