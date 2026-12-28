"""Recreate the prespecified run order and disjoint browser queues."""

import csv
import json
from pathlib import Path


def conditions():
    baseline = {f"suite{s}": dict(seed=s, thinking=False) for s in (42, 43, 44)}
    return {**baseline, "thinking42": dict(seed=42, thinking=True)}


def phases():
    groups = schedule()
    for block in ("store", "map"):
        yield (
            block,
            {site: ids for site, ids in groups[block].items() if site != "joint"},
        )
    ordered = sorted((i, key) for key, group in groups.items() for i in group["joint"])
    from itertools import groupby

    for key, series in groupby(ordered, key=lambda row: row[1]):
        yield key, {"joint": [i for i, _ in series]}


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
    print(json.dumps(dict(conditions=conditions(), phases=list(phases())), indent=2))


def verify_resets(receipts):
    """Compare fresh writable instances and volumes, holding images fixed."""
    from datetime import datetime

    expected = {
        "map": {"db-1", "web-1", "entry-1", "shopping_admin", "wikipedia"},
        "store": {"gitlab", "reddit", "shopping"},
        "admin": {"shopping_admin"},
    }
    static = {"lite-geocoder", "lite-tiles", "lite-car", "lite-foot", "lite-bike"}
    images, ready = {}, {}
    seen = set()
    for record in receipts:
        run, block = record["run"], record["block"]
        key = run, block
        if key in ready:
            raise ValueError("Duplicate receipt")
        ready[key] = datetime.fromisoformat(record["ready_utc"])
        services = record["services"]
        prefix = f"lite-{run}-"
        names = {prefix + name for name in expected[block]}
        if block == "map":
            names.update(static)
        if len(services) != len(names) or {s["service"] for s in services} != names:
            raise ValueError("Wrong application set")
        if sum(s["memory"] for s in services) > 18_000_000_000:
            raise ValueError("Site memory budget exceeded")
        for s in services:
            service = s["service"].removeprefix(prefix)
            if images.setdefault(service, s["image"]) != s["image"]:
                raise ValueError("Inconsistent application image")
            created, started = (
                datetime.fromisoformat(s[k].replace("Z", "+00:00"))
                for k in ("created", "started")
            )
            if not created <= started <= ready[key]:
                raise ValueError("Invalid lifecycle")
            if s["service"] in static:
                continue
            mounts = {m["target"]: m for m in s["mounts"]}
            if service in {"shopping_admin", "shopping", "reddit", "gitlab"} and mounts:
                raise ValueError("Application storage mounted from outside")
            if (
                service == "db-1"
                and mounts["/var/lib/postgresql/data"]["kind"] != "volume"
            ):
                raise ValueError("Missing database volume")
            if (
                service == "wikipedia"
                and mounts["/data/wikipedia_en_all_maxi_2022-05.zim"]["writable"]
            ):
                raise ValueError("Writable reference data")
            for value in [
                s["instance"],
                *[m["source_sha256"] for m in mounts.values() if m["writable"]],
            ]:
                if value in seen:
                    raise ValueError("An instance or writable store was reused")
                seen.add(value)
    return ready


def check_order(episodes, queues, ready):
    """Allow overlap across separate sites only, including login and scoring."""
    from datetime import datetime, timedelta

    def end(ordered, earliest):
        for i in ordered:
            e = episodes[i]
            start = datetime.fromisoformat(e["reset"]["at_utc"]) - timedelta(
                seconds=e["reset_s"]
            )
            if start < earliest:
                raise ValueError(f"Overlapping or out-of-order task {i}")
            earliest = start + timedelta(seconds=e["wall_s"])
        return earliest

    barrier = max(
        (end(ids, ready) for site, ids in queues.items() if site != "joint"),
        default=ready,
    )
    return end(queues.get("joint", []), barrier)
