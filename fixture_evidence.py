"""Check local state receipts for the navigation and tracking controls."""

from hashlib import sha256
import json
from datetime import datetime
from statistics import mean
from order_views import inspect


def read(path):
    return json.loads(path.read_bytes())


def validate_start(base, pre, arm):
    filters = {"placeholder": True}
    if arm != "clear":
        filters["increment_id"] = {"retain": "302", "match": "307"}[arm]
    if pre["state"] != dict(base, filter=filters):
        raise ValueError("State differs outside the saved view")
    if pre["search"] not in ("green", "yellow"):
        raise ValueError("Missing search readiness")


def verify(root, discovery):
    from order_fixture import changed

    snapshot = read(root / "snapshot.json")
    before = snapshot["before"]
    base = snapshot["base"]
    if (
        changed(before, base) != [302]
        or base["status"]["302"] != "canceled"
        or before["status"]["302"] == "canceled"
        or before.get("tracking")
        or before.get("address")
    ):
        raise ValueError("Unexpected state after cancellation")
    check = root / "check3"
    original = read(check / "historical.json")
    if (
        original != inspect(discovery, 307)
        or original["first_open"] != 302
        or original["ambiguous"]
    ):
        raise ValueError("First-detail detector failed")
    seen = {snapshot["instance"]}
    pages = {}
    timings = []
    trials = []
    for j, arm in enumerate(["retain", "clear"] * 5 + ["match", "clear"]):
        key = str(j) if j < 11 else "update"
        case = check / key
        allocation = read(case / "allocation.json")
        pre = read(case / "before.json")
        post = read(case / "after.json")
        if (
            allocation["arm"] != arm
            or allocation["image"] != snapshot["snapshot"]
            or allocation["trial"] != "check3-" + key
        ):
            raise ValueError("Wrong assignment")
        if (
            not datetime.fromisoformat(snapshot["created"])
            < datetime.fromisoformat(allocation["at"])
            < datetime.fromisoformat(pre["at"])
        ):
            raise ValueError("Invalid restore chronology")
        if pre["instance"] in seen:
            raise ValueError("Instance reused")
        seen.add(pre["instance"])
        validate_start(base, pre, arm)
        if j == 11:
            if (
                changed(base, post) != [307]
                or post.get("tracking") != [307]
                or read(case / "grader.json")["score"] != 1
            ):
                raise ValueError("Tracking control failed")
            continue
        if changed(base, post):
            raise ValueError("Navigation modified a record")
        result = read(case / "check.json")
        grid = result["grid"]
        if result["arm"] != arm or pages.setdefault(arm, grid) != grid:
            raise ValueError("Unstable rendered grid")
        if arm == "clear":
            if grid["filters"] or 307 not in grid["orders"] or len(grid["orders"]) < 2:
                raise ValueError("Cleared order list not visible")
        else:
            number = 302 if arm == "retain" else 307
            if grid["orders"] != [number] or str(number) not in grid["filters"]:
                raise ValueError("Incorrect restricted list")
        if j in (0, 1, 10):
            if (
                result["reached"],
                result["cancellation_grade"],
                result["initial_update_grade"],
            ) != ("#000000307", 1, 0):
                raise ValueError("Target or pre-update grade mismatch")
        if not 0 < pre["elapsed"] <= result["elapsed"]:
            raise ValueError("Invalid restore interval")
        if j < 10:
            timings.append(result["elapsed"])
        trials.append(
            dict(
                arm=arm,
                seconds=result["elapsed"],
                rows=len(grid["orders"]),
                reached=result.get("reached"),
            )
        )
    high = max(timings)
    pairs = 30 if high <= 60 else 20 if high <= 150 else 0
    if read(check / "timings.json") != dict(seconds=timings, maximum=high, pairs=pairs):
        raise ValueError("Pilot size differs from precommitted rule")
    return dict(
        timed=len(timings),
        mean_s=mean(timings),
        max_s=high,
        pairs=pairs,
        first_historical=original["first_open"],
        snapshot=snapshot["snapshot"],
        arms={
            k: dict(
                rows=len(v["orders"]), filters=v["filters"], digest=v["grid_sha256"]
            )
            for k, v in pages.items()
        },
        update=read(check / "update/grader.json"),
        starts=trials,
    )


def outputs(root, discovery):
    manifest = read(root / "hashes.json")
    actual = {
        str(p.relative_to(root)): sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*.json")
        if p.name != "hashes.json"
    }
    if manifest != actual:
        raise ValueError("Fixture evidence changed")
    yield "fixture.json", json.dumps(verify(root, discovery), indent=2) + "\n"
