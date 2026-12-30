"""Check the abandoned attempt from its request journals without scoring it."""
from datetime import datetime
import re

from replication import phases, verify_resets


def excluded_attempt(record, new_reset, runner, servers):
    earlier = record["reset"]
    key = ("thinking42", "store")
    start = verify_resets([earlier])[key]
    restart = verify_resets([new_reset])[key]
    old = {s["service"]: s["image"] for s in earlier["services"]}
    fresh = {s["service"]: s["image"] for s in new_reset["services"]}
    old_ids = {s["instance"] for s in earlier["services"]}
    if old != fresh or any(s["instance"] in old_ids for s in new_reset["services"]):
        raise ValueError("Expected fresh services from the same images")
    failure = datetime.fromisoformat(record["failure_recorded_utc"])
    created = [datetime.fromisoformat(s["created"].replace("Z", "+00:00"))
               for s in new_reset["services"]]
    if record["runner"] != runner or not start < failure < min(created) <= restart:
        raise ValueError("Unexpected runner or reset chronology")

    tasks = record["tasks"]
    rows = {r["task_id"]: r for r in tasks}
    block, lanes = next(phases())
    if block != key[1] or len(rows) != len(tasks) or set(rows) - set().union(*lanes.values()):
        raise ValueError("Unexpected or duplicate task")
    for lane in lanes.values():
        ids = [i for i in lane if i in rows]
        if not ids or ids != lane[:len(ids)]:
            raise ValueError("Missing task in the attempted prefix")
        previous = start
        for i in ids:
            row = rows[i]
            t = datetime.fromisoformat(row["start"])
            if not previous <= t < failure or row["completed"] is not (i != ids[-1]):
                raise ValueError("Unexpected dispatch order or in-flight task")
            if row["condition"] != key[0] or row["server"] not in servers:
                raise ValueError("Unexpected inference source")
            if not row["responses"]:
                raise ValueError("Empty journal")
            for entry in row["responses"]:
                usage = entry["usage"]
                if not re.fullmatch("[a-f0-9]{64}", entry["messages_sha256"]) or (
                    usage["prompt_tokens"] + usage["completion_tokens"] != usage["total_tokens"]
                ):
                    raise ValueError("Invalid request receipt")
            previous = t
    return dict(
        completed=sorted(i for i in rows if rows[i]["completed"]),
        in_flight=sorted(i for i in rows if not rows[i]["completed"]),
        responses=sum(len(r["responses"]) for r in tasks),
        fresh_services=len(old_ids),
        initial_ready_utc=start.isoformat(),
        failure_recorded_utc=failure.isoformat(),
        replacement_ready_utc=restart.isoformat(),
    )
