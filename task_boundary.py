"""Compare the input receipts before and after a single incomplete attempt."""
from datetime import datetime
import json
import re

from fixture_evidence import read
from replay import decision_messages, digest


def first_observation_change(original, resumed):
    """Identify a relative time change only if it explains both inputs in full."""
    time = re.compile(
        r'<time title="[^"]+" data-text="(\d+ minutes ago)" '
        r'data-bbox="[^"]+"> \1 </time>'
    )
    before, after = (time.findall(m[-1]["content"]) for m in (original, resumed))
    if len(before) == len(after) == 1 and before != after:
        source = original[-1]["content"]
        changed = dict(original[-1], content=source.replace(before[0], after[0]))
        if source.count(before[0]) == 2 and original[:-1] + [changed] == resumed:
            return f"relative time only ({before[0]} to {after[0]})"
    return "identical" if original == resumed else "unclassified"


def verify_boundary(folder, store, group):
    from verify import check_usage

    attempted, *answers = [
        json.loads(line) for line in (folder / "attempt.jsonl").read_text().splitlines()
    ]
    resumed = read(folder / "resume.json")
    incident = read(folder / "incident.json")
    requests = read(folder / "requests.json")
    checked = read(folder / "continuity.json")
    i = attempted["task_id"]
    episode = group[i]
    if (
        len(answers) != 6
        or len(requests) != len(answers)
        or i != 122
        or incident["cause"] != (
            "client-side stop before request 7 was sent; "
            "restarted at the verified task boundary"
        )
        or resumed != dict(attempted, start=resumed["start"])
        or attempted["condition"] != store["run"]
        or attempted["server"] != episode["server_sha256"]
        or not datetime.fromisoformat(store["ready_utc"])
        < datetime.fromisoformat(attempted["start"])
        < datetime.fromisoformat(checked["at"])
        < datetime.fromisoformat(resumed["start"])
        < datetime.fromisoformat(episode["reset"]["at_utc"])
    ):
        raise ValueError("Invalid task boundary")
    expected = [
        [s["instance"], s["image"], s["started"], "running", "0", "0", "false"]
        for s in store["services"]
    ]
    if expected != [line.split() for line in checked["services"]]:
        raise ValueError("Site instance changed")
    previous = sorted(
        k for k, item in group.items()
        if datetime.fromisoformat(item["reset"]["at_utc"])
        < datetime.fromisoformat(checked["at"])
    )
    if previous != checked["completed"] or i in previous:
        raise ValueError("Earlier results do not match the recorded task boundary")
    rows = []
    for n, (messages, receipt) in enumerate(zip(requests, answers), 1):
        check_usage(receipt["usage"], 2048)
        old = digest(messages)
        if (
            len(messages) != 2 * n
            or old != receipt["messages_sha256"]
            or episode["intent"] not in messages[1]["content"]
            or messages[-1]["role"] != "user"
        ):
            raise ValueError("Unverified request from interrupted attempt")
        new = (
            episode["steps"][n - 1]["messages_sha256"]
            if n <= len(episode["steps"])
            else ""
        )
        rows.append(
            dict(
                run=attempted["condition"],
                lite_id=i,
                decision=n,
                original_sha256=old,
                resumed_sha256=new,
                comparison=("same" if old == new else "different") if new else "ended",
                first_request_change=(
                    first_observation_change(messages, next(decision_messages(episode)))
                    if n == 1 and new else ""
                ),
            )
        )
    return rows
