"""Run one reset block with a single policy channel and independent browsers."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock

from replication import conditions, phases, verify_resets
from protocol import params
from server_record import validate


def command(i, condition, key, output):
    args = [
        sys.executable,
        "-u",
        "study.py",
        str(i),
        "--endpoint",
        "stdio",
        "--seed",
        str(condition["seed"]),
        "--server-sha256",
        key,
        "--out",
        str(output),
    ]
    for option in ("greedy", "thinking"):
        if condition.get(option):
            args.append("--" + option)
    return args


def run(args):
    import requests
    from verify import task_index

    layout = list(phases())
    block_id, queues = layout[args.phase]
    activations = sum(
        key == block_id and (j == 0 or layout[j - 1][0] != key)
        for j, (key, _) in enumerate(layout[: args.phase + 1])
    )
    fname = "reset.json" if activations == 1 else f"resume-{activations - 1}.json"
    receipt = Path(".scratch/instances") / args.run / block_id / fname
    block = json.loads(receipt.read_text())
    if (args.run, block_id) not in verify_resets([block]):
        raise ValueError("Wrong reset")
    data = args.server.read_bytes()
    validate(json.loads(data))
    key = sha256(data).hexdigest()
    condition = conditions()[args.run]
    expected = params(**condition)
    output = args.out / args.run
    output.mkdir(parents=True, exist_ok=True)
    for _, prior in layout[: args.phase]:
        if any(
            not (output / f"{i:03d}.json").exists()
            for ids in prior.values()
            for i in ids
        ):
            raise ValueError("Missing an earlier phase")
    if any(
        (output / f"{i:03d}{suffix}").exists()
        for ids in queues.values()
        for i in ids
        for suffix in (".json", ".partial")
    ):
        raise ValueError("Preserve the previous block and reset before repeating it")
    path = output / (block_id + ".json" if activations == 1 else f"{block_id}-{fname}")
    if path.exists() and path.read_bytes() != receipt.read_bytes():
        raise ValueError("Changed application receipt")
    path.write_bytes(receipt.read_bytes())
    index = task_index()
    lock = Lock()

    def lane(ids):
        for i in ids:
            scope = "+".join(sorted(index[i]["sites"].split("+")))
            env = dict(
                os.environ,
                PLAYWRIGHT_BROWSERS_PATH=str(Path(".cache/scopes").resolve() / scope),
            )
            with subprocess.Popen(
                command(i, condition, key, output),
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            ) as browser:
                for line in browser.stdout:
                    if not line.startswith("REQUEST "):
                        print(line, end="", flush=True)
                        continue
                    body = json.loads(line[8:])
                    if {k: v for k, v in body.items() if k != "messages"} != expected:
                        raise ValueError("Unplanned request")
                    with lock:
                        response = requests.post(
                            args.endpoint.rstrip("/") + "/chat/completions",
                            json=body,
                            timeout=180,
                        )
                        response.raise_for_status()
                    print(json.dumps(response.json()), file=browser.stdin, flush=True)
                if browser.wait():
                    raise RuntimeError(
                        f"Interrupted task {i}. Inspect saved state before proceeding."
                    )

    with ThreadPoolExecutor(max_workers=3) as threads:
        list(threads.map(lane, queues.values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("run", choices=conditions())
    p.add_argument("phase", type=int, choices=range(len(list(phases()))))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--server", type=Path, required=True)
    p.add_argument("--endpoint", default="http://127.0.0.1:8000/v1")
    run(p.parse_args())
