"""Check cue availability in five scripted requests to the administrator site."""

import argparse
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from replay import replay

COMMANDS = (
    ['do(action="Scroll Down")'] * 2
    + ['do(action="Scroll Up")'] * 2
    + ['exit(message="Test only")']
)
RECORD = Path(__file__).resolve().parent / "results/environment/term-scroll.json"


def collect(task_id=8):
    from study import episode, params, tasks

    received = []
    output = io.StringIO()

    def respond():
        line = next(
            s
            for s in reversed(output.getvalue().splitlines())
            if s.startswith("REQUEST ")
        )
        request = json.loads(line.removeprefix("REQUEST "))
        array = json.dumps(
            request["messages"],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        command = COMMANDS[len(received)]
        received.append(hashlib.sha256(array.encode()).hexdigest())
        message = dict(content=f"<answer>{command}</answer>")
        return json.dumps(
            dict(choices=[dict(message=message, finish_reason="stop")], usage={})
        )

    with (
        tempfile.TemporaryDirectory() as tmp,
        patch("builtins.input", respond),
        redirect_stdout(output),
    ):
        trace = episode(
            tasks[task_id], "stdio", params(42, False), Path(tmp), fixture=True
        )
    trace["received_sha256"] = received
    return trace


def inspect(trace, task_id=8):
    steps = trace["steps"]
    if (
        trace["kind"] != "fixture"
        or trace["task_id"] != task_id
        or trace["received_sha256"] != [s["messages_sha256"] for s in steps]
        or [s["command"] for s in steps] != COMMANDS
        or [s["action"] for s in steps] != ["SCROLL"] * 4 + ["STOP"]
        or any(s.get("execution_error") for s in steps)
    ):
        raise ValueError("Scripted scroll or recipient digest mismatch")
    cues = (
        ["nike", "Last Search Terms", "Top Search Terms"]
        if task_id == 8
        else ["Jan 2023"]
    )
    cues.append(trace["intent"])
    return {
        cue: [r["decision"] for r in replay(trace, cue) if r["in_messages"]]
        for cue in cues
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--collect", type=Path, help="Run a scripted fixture and save a new record"
    )
    parser.add_argument(
        "--task",
        type=int,
        choices=(0, 8),
        default=8,
        help="First primary task (0) or search term diagnostic (8)",
    )
    args = parser.parse_args()
    if args.task != 8 and not args.collect:
        parser.error("Use --collect to run the first task")
    data = collect(args.task) if args.collect else json.loads(RECORD.read_text())
    if args.collect:
        with args.collect.open("x") as out:
            json.dump(data, out, indent=2, ensure_ascii=False)
            out.write("\n")
    print(json.dumps(inspect(data, args.task), indent=2))
