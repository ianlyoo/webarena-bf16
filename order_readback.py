"""Bind an after-only order lookup to its query, application and task clock."""

from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import json


def post_task_read(group, folder, task, case):
    read = json.loads((folder / f"{case}-read.json").read_bytes())
    reset = json.loads((folder / "map.json").read_bytes())
    run = reset["run"]
    (site,) = [
        s for s in reset["services"] if s["service"] == f"lite-{run}-shopping_admin"
    ]
    script = Path(__file__).with_name(f"check_{case}.php").read_bytes()
    if (read["instance"], read["image"], read["run"], read["query_sha256"]) != (
        site["instance"],
        site["image"],
        run,
        sha256(script).hexdigest(),
    ):
        raise ValueError("Readback must use the recorded query and the same site")
    e = group[task]
    end = datetime.fromisoformat(e["reset"]["at_utc"]) + timedelta(
        seconds=e["wall_s"] - e["reset_s"]
    )
    at = datetime.fromisoformat(read["at"])
    if not end < at:
        raise ValueError("Readback preceded the episode")
    intervening = [
        i
        for i, r in sorted(group.items())
        if r["sites"] == ["shopping_admin"]
        and end < datetime.fromisoformat(r["reset"]["at_utc"]) < at
    ]
    return read, run, script, end, intervening
