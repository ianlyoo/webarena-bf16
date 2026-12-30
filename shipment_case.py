"""Link a post hoc shipment example to its UI route and independent order reads."""

import re
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from order_fixture import changed
from order_views import inspect


def evidence(episode, before, after):
    steps = episode["steps"]
    if (episode["task_id"], episode["settings"]["seed"], len(steps)) != (115, 1212, 7):
        raise ValueError("Expected the selected shipment episode")
    task = re.search(
        r"order #(\d+) with the DHL tracking number (\d+)", episode["intent"]
    )
    target, number = int(task[1]), task[2]
    lookup = inspect(episode, target)
    if lookup["first_grid"] or lookup["first_step"] or lookup["ambiguous"]:
        raise ValueError("Revisit the order-detail classification")

    def page(n):
        return BeautifulSoup(steps[n - 1]["state"]["html"], "html.parser")

    def element(n):
        return page(n).find(id=steps[n - 1]["element"])

    def text(node):
        return " ".join(node.stripped_strings)

    link = element(3)
    shipment, order = map(int, re.findall(r"\b0\d{8}\b", text(link.find_parent("tr"))))
    paths = [urlsplit(s["state"]["url"]).path for s in steps]
    if (
        text(element(2)) != "Shipments"
        or text(link) != "View"
        or not paths[2].endswith("/sales/shipment/")
        or any(
            not path.endswith(f"/sales/shipment/view/shipment_id/{shipment}/")
            for path in paths[3:]
        )
        or f"Order # {order:09d}" not in text(page(4))
        or order == target
    ):
        raise ValueError("Cannot link the shipment to a different order")
    field = element(5)
    button = element(6)
    table = button.find_parent("table")
    if (
        [s["action"] for s in steps[4:]] != ["TYPE", "CLICK", "STOP"]
        or any(s.get("execution_error") for s in steps[:6])
        or field.name != "input"
        or field.get("data-value")
        or [text(c) for c in table.find_all("th")]
        != ["Carrier", "Title", "Number", "Action"]
        or table.find_all("input")[-1]["id"] != field["id"]
        or number not in steps[4]["command"]
        or table.find(id=field["id"]).get("data-value") != number
        or table.find("select").get("data-value") != "custom"
        or text(button) != "Add"
    ):
        raise ValueError("Tracking input or submission cannot be verified")

    def tracking_row(doc):
        return any(
            [text(c) for c in tr.find_all("td")] == ["Custom Value", number]
            for tr in doc.find_all("tr")
        )

    final = BeautifulSoup(episode["final_state"]["html"], "html.parser")
    if any(tracking_row(page(n)) for n in (5, 6)) or not all(
        tracking_row(doc) for doc in (page(7), final)
    ):
        raise ValueError("Missing change in displayed tracking row")
    a, b = before["state"], after["state"]
    if (
        changed(a, b) != [order]
        or a["orders"][str(target)] != b["orders"][str(target)]
        or a.get("tracking")
        or b.get("tracking")
        or a["filter"].get("increment_id") != "302"
        or a["filter"] != b["filter"]
    ):
        raise ValueError("Independent order or bookmark evidence changed")
    answer = episode["model_answer"]
    if (
        f"#{target} has been updated" not in answer
        or number not in answer
        or episode["score"] != 0
    ):
        raise ValueError("Unexpected answer or score")
    return dict(
        trial="g1-1212-retain",
        task=episode["task_id"],
        target=target,
        shipment=shipment,
        observed_order=order,
        number=number,
        tracking_label="Custom Value",
        select_shipment=3,
        order_shown=4,
        enter=5,
        add=6,
        row_shown=7,
        answer=answer,
        grade=episode["score"],
        first_grid=lookup["first_grid"],
        first_detail=lookup["first_open"],
        before=before["at"],
        after=after["at"],
        changed_orders=changed(a, b),
        matching_dhl_before=a.get("tracking", []),
        matching_dhl_after=b.get("tracking", []),
    )


def findings(c):
    return (
        "### A write without an order-detail page\n\n"
        f"In [a trial selected after inspection](tables/shipment-write.json), the request named order {c['target']}. "
        f"The agent went straight to Shipments and opened shipment {c['shipment']} at decision {c['select_shipment']}. "
        f"The next page identified order {c['observed_order']}. At {c['enter']} the agent typed the requested number "
        f"and at {c['add']} clicked Add. A new row at {c['row_shown']} displayed the number as “{c['tracking_label']}”. "
        f"The agent reported success on {c['target']} and scored {c['grade']}.\n\n"
        f"Only the digest for order {c['observed_order']} changed between the independent reads. "
        "The database check for the number together with the title DHL found no match in either read. "
        "The exact number is visible on the page. The digest alone cannot identify the changed field. "
        "This counted as a wrong-record change and no order-detail view. The agent never saw the order grid, "
        "so the example gives no evidence that its saved filter caused the change."
    )
