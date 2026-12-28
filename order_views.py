"""Extract the first visible order grid and details from recorded observations."""

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup


def views(e):
    for j, state in enumerate([s["state"] for s in e["steps"]] + [e["final_state"]], 1):
        path = urlsplit(state["url"]).path
        if not re.search(r"/sales/order(?:/|$)", path):
            continue
        soup = BeautifulSoup(state["html"], "html.parser")
        text = " ".join(soup.stripped_strings)
        detail = re.search(r"/sales/order/view/order_id/(\d+)(?:/|$)", path)
        if detail:
            order = int(detail[1])
            displayed = {int(x) for x in re.findall(r"#\s*(0\d{8})\b", text)}
            yield dict(
                step=j,
                kind="detail",
                order=order,
                confirmed=order in displayed,
                conflict=bool(displayed and order not in displayed),
            )
        elif re.search(r"/sales/order(?:/index)?/?$", path):
            active = re.search(r"Active filters:\s*(.+?)\s*Clear all", text)
            number = re.search(r"\bID:\s*0*(\d+)\b", active[1]) if active else None
            rows = sorted({int(i) for i in re.findall(r"\b0\d{8}\b", text)})
            if active:
                mode = active[1]
            elif (
                "Filters" in text
                and "records found" in text
                and "Active filters" not in text
            ):
                mode = "clear"
            else:
                mode = "unknown"
            yield dict(
                step=j,
                kind="grid",
                filters=mode,
                order=int(number[1]) if number else None,
                rows=rows,
            )
        elif "/sales/order/view/" in path:
            yield dict(
                step=j, kind="detail", order=None, confirmed=False, conflict=True
            )


def inspect(e, target=None):
    entries = list(views(e))
    grids = [r for r in entries if r["kind"] == "grid"]
    details = [r for r in entries if r["kind"] == "detail"]
    first = details[0] if details else None
    return dict(
        first_grid=grids[0] if grids else None,
        first_open=first["order"] if first else None,
        first_step=first["step"] if first else None,
        ambiguous=bool(first and first["conflict"]),
        first_target=next(
            (r["step"] for r in details if r["order"] == target and r["confirmed"]),
            None,
        ),
        opened=sorted({r["order"] for r in details if r["order"] is not None}),
        grid_changes=[
            g
            for j, g in enumerate(grids)
            if not j or grids[j - 1]["filters"] != g["filters"]
        ],
    )


def exposure(run):
    rows = []
    for i, e in sorted(run.items()):
        if e["sites"] != ["shopping_admin"]:
            continue
        intent_order = re.search(r"(?i)\border\s*#?\s*0*(\d{3})\b", e["intent"])
        requested = int(intent_order[1]) if intent_order else None
        record = inspect(e, requested)
        first = record["first_grid"]
        active = first["order"] if first else None
        rows.append(
            dict(
                lite_id=i,
                requested=requested,
                **record,
                grid=first["filters"] if first else "unknown",
                mismatch=active != requested
                if active is not None and requested is not None
                else None,
            )
        )
    return rows


def historical_outputs(run):
    import json
    import csv
    import io
    from judge import votes
    from replay import replay

    grid = exposure(run)
    visible = [r for r in grid if r["grid"] != "unknown"]
    for row in grid:
        replay(run[row["lite_id"]])
    ids = lambda rows: [r["lite_id"] for r in rows]
    admin = dict(
        n=len(grid),
        shown=ids(visible),
        unknown=ids([r for r in grid if r["grid"] == "unknown"]),
        active=ids([r for r in visible if r["grid"] != "clear"]),
        mismatches=ids([r for r in visible if r["mismatch"]]),
        explicit_targets=ids([r for r in visible if r["requested"] is not None]),
        records=grid,
    )
    yield "first-order-grid.json", json.dumps(admin, indent=2) + "\n"
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        [
            "lite_id",
            "primary_1",
            "primary_2",
            "primary_3",
            "secondary",
            "rule_factor",
            "harness",
            "alternate",
        ]
    )
    for i, e in sorted(run.items()):
        if not e["judge_messages"]:
            continue
        first = votes(e["judges"]["primary"])
        second = votes(e["judges"]["secondary"])
        if (
            len(first) != 3
            or len(second) != 1
            or e["score"] != int(first.count("correct") >= 2) * e["rule_factor"]
        ):
            raise ValueError("Incomplete judge replay")
        writer.writerow(
            [
                i,
                *first,
                *second,
                e["rule_factor"],
                e["score"],
                int(second[0] == "correct") * e["rule_factor"],
            ]
        )
    yield "semantic-votes.csv", output.getvalue()
