"""Replay stored replies without rerunning the browser or changing their grades."""

from collections import Counter
from pathlib import Path
import csv
import json
import re
import sys
from study import parse, prompt


def back_form(command):
    """Distinguish two exact spellings, without inferring intent from other text."""
    return {
        "go_backward()": "direct",
        'do(action="go_backward")': "wrapped",
    }.get((command or "").strip(), "")


def message_lf(command):
    """Count literal line feeds inside a simple double-quoted exit argument.

    Leave other spellings, escapes and embedded quotes unclassified. This
    diagnostic never rewrites a command or determines eligibility.
    """
    match = re.fullmatch(r'exit\(message="([^"\\\r]*)" *\)', (command or "").strip())
    return match[1].count("\n") if match else None


def decisions(root, runs=("suite42", "suite43", "suite44", "thinking42"), *, diagnostic=False):
    template = prompt()
    for run in runs:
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
                row = dict(
                    run=run,
                    lite_id=task,
                    step=step,
                    cause=cause,
                    original=s["action"],
                    replay=repaired,
                    error=err or "",
                )
                if diagnostic:
                    usage = s["usage"]
                    details = usage.get("completion_tokens_details") or {}
                    row.update(
                        back_form=back_form(s["command"]),
                        message_lf=message_lf(s["command"]),
                        finish=s["finish"],
                        rejected=int(bool(s["parse_error"])),
                        completion_tokens=usage["completion_tokens"],
                        reasoning_tokens=details.get("reasoning_tokens"),
                        has_content=int(bool((s["raw"]["content"] or "").strip())),
                    )
                yield row


if __name__ == "__main__":
    rows = list(decisions(Path(sys.argv[1])))
    with Path(sys.argv[2]).open("w") as f:
        writer = csv.DictWriter(f, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), Counter(r["cause"] for r in rows))
