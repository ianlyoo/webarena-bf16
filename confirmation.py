"""New paired trials on the visible order fixture."""

import argparse
import json
from pathlib import Path
from random import Random


def trials():
    rng = Random(116003)
    position = 0
    for thinking, base in [(False, 2101), (True, 2201)]:
        for seed in range(base, base + 54):
            arms = ("clear", "retain") if rng.getrandbits(1) else ("retain", "clear")
            for arm in arms:
                position += 1
                yield dict(
                    study="E3",
                    trial=f"e3-{seed}-{arm}",
                    task_id=125,
                    seed=seed,
                    thinking=thinking,
                    arm=arm,
                    position=position,
                )


def fields(name):
    from order_fixture import docker

    query = Path(__file__).with_name("address_fields.php").read_text()
    return json.loads(docker("exec", "-i", name, "php", data=query.encode()))


if __name__ == "__main__":
    from order_trials import run_trial

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--position", type=int, required=True)
    parser.add_argument("--server-sha256", required=True)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/v1")
    args = parser.parse_args()
    plan = list(trials())
    if not 1 <= args.position <= len(plan):
        parser.error("Position outside allocation")
    spec = plan[args.position - 1]
    run_trial(
        args.snapshot,
        args.out / spec["trial"],
        spec,
        args.server_sha256,
        args.endpoint,
        read_fields=fields,
    )
