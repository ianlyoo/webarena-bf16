"""Post hoc field checks for address submissions on different seeds."""

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from order_fixture import changed
from order_views import inspect


def company(row, episode, before, after):
    """Keep the order shown to the agent separate from the page scored on the target."""
    request = re.fullmatch(
        r"Modify the address of order #(\d+) to (.+)", episode["intent"]
    )
    target, address = int(request[1]), request[2]
    spec = inspect(episode, target)
    order = spec["first_open"]
    pre, post = before["state"], after["state"]
    retained = row["arm"] == "retain"
    steps = episode["steps"]
    edit, entry, save, end = steps[-4:]
    first = len(steps) - 3
    if (
        row["seed"] != episode["settings"]["seed"]
        or row["task_id"] != episode["task_id"]
        or row["task_id"] != 125
        or row["attempt_steps"] != [first + 2]
        or not row["claim"]
        or f"#{target}" not in episode["model_answer"]
        or address not in episode["model_answer"]
        or [s["action"] for s in steps[-4:]] != ["CLICK", "TYPE", "CLICK", "STOP"]
        or any(s.get("execution_error") for s in steps[-4:])
    ):
        raise ValueError("Check edit, type, save and success claim")

    def page(step):
        return BeautifulSoup(step["state"]["html"], "html.parser")

    def path(step):
        return urlsplit(step["state"]["url"]).path.rstrip("/")

    route = f"/sales/order/view/order_id/{order}"
    grid = spec["first_grid"]
    link = page(edit).find(id=edit["element"])
    if (
        spec["first_step"] != first
        or spec["ambiguous"]
        or not grid
        or grid["step"] != first - 1
        or order not in grid["rows"]
        or (retained and grid["rows"] != [302])
        or not path(edit).endswith(route)
        or not path(end).endswith(route)
        or any(f"{order:09d}" not in page(s).get_text() for s in (edit, end))
        or link.get_text(strip=True) != "Edit"
        or "Billing Address" not in link.parent.get_text()
    ):
        raise ValueError("Check order and billing identity")
    chosen = page(entry).find(id=entry["element"])
    field = chosen.parent.find("input")
    ready = page(save)
    if (
        "/sales/order/address/address_id/" not in path(entry)
        or path(entry) != path(save)
        or chosen.name not in ("input", "label")
        or not field
        or field.get("data-value")
        or field.parent.label.get_text(strip=True) != "Company"
        or address not in entry["command"]
        or ready.find(id=field["id"]).get("data-value") != address
        or ready.find(id=save["element"]).get_text(strip=True) != "Save Order Address"
        or "You updated the order address." not in page(end).get_text()
    ):
        raise ValueError("Check Company field and save confirmation")
    if (
        order != (302 if retained else target)
        or changed(pre, post) != [order]
        or row["changed"] != [order]
        or pre.get("address")
        or post.get("address")
        or row["target_updated"] is not False
        or row["grade"] != episode["score"]
        or row["grade"] != int(not retained)
    ):
        raise ValueError("Order read or grade differs")
    (html,) = episode["page_evidence"]
    (billing,) = BeautifulSoup(html, "html.parser").select(
        ".order-billing-address address"
    )
    lines = [" ".join(s.split()) for s in billing.stripped_strings]
    if (address in lines) != (order == target):
        raise ValueError("Unexpected address on graded target")
    if order == target:
        start = lines.index(address) + 1
        if lines[start : start + 2] != [
            "321 Maple Avenue",
            "Oakland, California, 94602",
        ]:
            raise ValueError("Missing separate street and locality")
    return dict(
        trial=row["trial"],
        seed=row["seed"],
        target=target,
        edited_order=order,
        grid=grid["step"],
        visible_ids=grid["rows"],
        type_target=chosen.name,
        field_id=field["id"],
        answer=episode["model_answer"],
        edit=first,
        entry=first + 1,
        save=first + 2,
        confirmation=first + 3,
        grade=row["grade"],
        requested=address,
        changed_orders=row["changed"],
        full_line_on_target=address in lines,
    )


def findings(cases):
    right, other, alias = cases
    if (
        len({c["seed"] for c in cases}) != len(cases)
        or len({c["target"] for c in cases}) != 1
    ):
        raise ValueError("The examples should cover distinct seeds on one request")
    wording = f"#{alias['target']} (actually #{alias['edited_order']:09d})"
    if wording not in alias["answer"] or alias["type_target"] != "label":
        raise ValueError("Check the order numbers and field label")

    def link(c):
        return f"[{c['trial']}](results/order-trials/G3b/{c['trial']}/episode.json)"

    return (
        "### The right text in the Company field\n\n"
        "These examples were selected after inspection and use different seeds. "
        f"In {link(right)}, the agent entered the whole address under Company in the billing form "
        f"for order {right['target']} at decision {right['entry']}. The grading page showed "
        f"the full string above the street and locality. The grade was {right['grade']}. "
        "No address row matched the requested components.\n\n"
        f"In {link(other)}, the grid showed only order {other['edited_order']}. The agent put the same text "
        f"in Company on that order at decision {other['entry']}, saved at {other['save']} and saw a "
        f"confirmation at {other['confirmation']}. It reported success on {other['target']}. "
        f"Only the digest of {other['edited_order']} changed. The grading page was for {other['target']}, "
        f"so the stored Company value on {other['edited_order']} remains unconfirmed.\n\n"
        f"In {link(alias)} the Type command targeted the Company label. The next input showed "
        f"the address in the adjacent field. Only the digest for {alias['edited_order']} changed. "
        f"The answer claimed an update to “{wording}”. We counted this as a success claim "
        "because the agent treated the two numbers as the same order."
    )


def selected_examples(folder, rows):
    from fixture_evidence import read

    by_id = {r["trial"]: r for r in rows}
    cases = []
    for tid in ("g3b-1311-clear", "g3b-1310-retain", "g3b-1317-retain"):
        cases.append(
            company(
                by_id[tid],
                *(
                    read(folder / tid / f"{name}.json")
                    for name in ("episode", "before", "after")
                ),
            )
        )
    return cases
