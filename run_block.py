"""Run one reset block with a single policy channel and independent browsers."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock

from prepare import ROOT
from replication import conditions, phases, verify_resets
from server_record import LENGTH, validate


def experiment_runs():
    from matched_runs import ORDER

    specs = conditions()
    for name in ORDER:
        specs[name] = dict(seed=int(name[-2:]), thinking=name.startswith("e1on"))
    if (ROOT / "exit-cohort.csv").is_file():
        from repair_design import conditions as repair_conditions

        specs.update(repair_conditions("cohort"))
    return specs


def schedule(name):
    if not name.startswith("e2"):
        return list(phases())
    from repair_design import layout

    with (ROOT / "exit-cohort.csv").open() as f:
        ids = sorted({int(row["lite_id"]) for row in csv.DictReader(f)})
    return layout(phases(), ids)


def saved_pair(name):
    from confirmation import trials
    from repair_design import conditions as repair_conditions

    index = list(repair_conditions("cohort")).index(name)
    stream = [trial for trial in trials() if trial["thinking"]]
    return stream[2 * index:2 * index + 2]


def command(i, condition, key, output, script="study.py"):
    args = [
        sys.executable,
        "-u",
        str(script),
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


def request(endpoint, body, expected):
    import requests

    if {k: v for k, v in body.items() if k != "messages"} != expected:
        raise ValueError("Unplanned request")
    budget = expected["max_tokens"] or LENGTH
    response = requests.post(
        endpoint.rstrip("/") + "/chat/completions",
        json=body,
        timeout=60 + (budget + 7) // 8,
    )
    if response.status_code == 400:
        # study.py verifies the limit and token counts before recording a stop.
        return {"http_status": 400, "error": response.json()["error"]}
    response.raise_for_status()
    return response.json()


def run(args):
    from verify import task_index

    layout = schedule(args.run)
    if not 0 <= args.phase < len(layout):
        raise ValueError("Phase outside the selected run")
    if args.views and (not args.run.startswith("e2") or args.phase != 0):
        raise ValueError("Use --views only in the first repair phase")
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
    condition = experiment_runs()[args.run]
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

    def browser_process(argv, scope, settings):
        from verify import expected_request

        expected = expected_request(settings)
        env = dict(
            os.environ,
            PLAYWRIGHT_BROWSERS_PATH=str(Path(".cache/scopes").resolve() / scope),
        )
        with subprocess.Popen(
            argv, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        ) as browser:
            for line in browser.stdout:
                if not line.startswith("REQUEST "):
                    print(line, end="", flush=True)
                    continue
                body = json.loads(line[8:])
                with lock:
                    reply = request(args.endpoint, body, expected)
                    if args.views and not extra:
                        extra.append(threads.submit(order_pair))
                print(json.dumps(reply), file=browser.stdin, flush=True)
            if browser.wait():
                raise RuntimeError(f"Interrupted browser in {scope}. Inspect saved state.")

    def order_pair():
        for trial in pair:
            # Always run the saved-filter trials with the original policy.
            argv = [
                sys.executable, "-u", "confirmation.py", str(args.views),
                str(args.out / "confirmation"), "--position", str(trial["position"]),
                "--endpoint", "stdio", "--server-sha256", key,
            ]
            browser_process(argv, "shopping_admin", dict(seed=trial["seed"], thinking=True))

    def lane(ids):
        for i in ids:
            scope = "+".join(sorted(index[i]["sites"].split("+")))
            browser_process(command(i, condition, key, output, script), scope, condition)

    extra = []
    if args.views:
        if (block_id != "store" or len(queues) > 2
                or not set(queues) <= {"gitlab", "reddit", "shopping"}):
            raise ValueError("No independent administrator lane")
        pair = saved_pair(args.run)
        if any((args.out / "confirmation" / t["trial"]).exists() for t in pair):
            raise ValueError("Preserve previous saved-filter trials")
        if not (args.views / "snapshot.json").is_file():
            raise ValueError("Missing administrator snapshot")
    if args.run.startswith("e2") and args.phase == 0:
        labels = {
            str(i): "shared" if args.views and phase == 0 else "alone"
            for phase, (_, lanes) in enumerate(layout)
            for ids in lanes.values() for i in ids
        }
        (output / "lanes.json").write_text(json.dumps(labels, indent=2) + "\n")
    with TemporaryDirectory() as tmp:
        script = Path("study.py")
        if condition.get("repaired"):
            from repair import build

            root = Path(tmp) / "runner"
            build(root)
            script = root / "study.py"
        with ThreadPoolExecutor(max_workers=3) as threads:
            list(threads.map(lane, queues.values()))
            if args.views:
                job, = extra
                job.result()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("run", choices=experiment_runs())
    p.add_argument("--views", type=Path, help="Run the assigned order pair with this snapshot")
    p.add_argument("phase", type=int, choices=range(len(list(phases()))))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--server", type=Path, required=True)
    p.add_argument("--endpoint", default="http://127.0.0.1:8000/v1")
    run(p.parse_args())
