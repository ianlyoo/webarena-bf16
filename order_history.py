"""Compare the recorded 110 to 115 sequence without treating it as an intervention."""

from datetime import datetime
import re
from bs4 import BeautifulSoup
from order_views import views, inspect
from replay import decision_messages

SEQUENCE = (110, 113, 114, 115)


def record(group):
    times = [datetime.fromisoformat(group[i]["reset"]["at_utc"]) for i in SEQUENCE]
    if any(a >= b for a, b in zip(times, times[1:])):
        raise ValueError("Unexpected administrator order")
    output = {}
    for i in SEQUENCE:
        episode = group[i]
        if episode["task_id"] != i or episode["reset"]["login_attempts"] != [
            "shopping_admin"
        ]:
            raise ValueError("Check the administrator context")
        messages = list(decision_messages(episode))
        grids = []
        for view in views(episode):
            j = view["step"]
            if view["kind"] != "grid" or j > len(messages):
                continue
            page = BeautifulSoup(messages[j - 1][-1]["content"], "html.parser")
            found = re.search(
                r"\b([0-9,]+) records? found\b", " ".join(page.stripped_strings)
            )
            grids.append(
                dict(
                    decision=j,
                    filter=view["filters"],
                    result_count=int(found[1].replace(",", "")) if found else None,
                    visible_ids=view["rows"],
                    messages_sha256=episode["steps"][j - 1]["messages_sha256"],
                )
            )
        detail = inspect(episode)
        output[str(i)] = dict(
            reset=episode["reset"]["at_utc"],
            grids=grids,
            first_detail=detail["first_open"],
            detail_step=detail["first_step"],
            conflicting_detail=detail["ambiguous"],
            detail_in_final_state_only=detail["first_step"] == len(messages) + 1,
        )
    (status,) = group[110]["page_evidence"]
    return dict(status=status or "—", records=output)


def findings(series):
    lines = [
        "### Did the same saved view recur?",
        "",
        "The [four-task sequences](tables/order-history.json) below are observational. Each grid entry comes from a model input. The record count is the total shown by the site, which can exceed the rows on a rendered page or in a viewport. A dash means no such observation.",
        "",
        "| Run | Last grid on 110 | Status at grading | Grid on 113 or 114 | First grid on 115 | Records found | First detail on 115 |",
        "|---|---|---|---|---|---:|---:|",
    ]
    for name, data in series.items():
        rows = data["records"]
        left = rows["110"]["grids"]
        right = rows["115"]["grids"]
        last = left[-1]["filter"] if left else "—"
        first = right[0]["filter"] if right else "—"
        count = right[0]["result_count"] if right else None
        middle = ", ".join(i for i in ("113", "114") if rows[i]["grids"]) or "—"
        opened = rows["115"]["first_detail"]
        if rows["115"]["conflicting_detail"]:
            opened = "uncertain"
        label = (
            "Discovery" if name == "primary" else "Seed " + name.removeprefix("suite")
        )
        lines.append(
            f"| {label} | {last} | {data['status']} | {middle} | {first} | {count if count is not None else '—'} | {opened or '—'} |"
        )
    lines.extend(
        [
            "",
            "A keyword search and an ID filter can show the same digits while returning different records. A matching display at two decisions cannot establish uninterrupted persistence. Only the controlled pilot starts both arms from the same cancellation.",
        ]
    )
    return "\n".join(lines)
