"""Verify a post hoc read of a misplaced address in the first uniform run."""

from urllib.parse import urlsplit
import re

from bs4 import BeautifulSoup

from order_readback import post_task_read
from order_views import inspect as order_views


def evidence(group, folder):
    read, run, script, end, intervening = post_task_read(group, folder, 125, "address")
    e = group[125]
    steps = e["steps"]

    def soup(n):
        return BeautifulSoup(steps[n - 1]["state"]["html"], "html.parser")

    def path(n):
        return urlsplit(steps[n - 1]["state"]["url"]).path

    (typed,) = [n for n, s in enumerate(steps, 1) if s["action"] == "TYPE"]
    invoice, save, claim = typed - 1, typed + 1, typed + 2
    number = re.search(r"/invoice/view/invoice_id/(\d+)/", path(invoice))
    order = re.search(r"Order #\s*(\d+)", " ".join(soup(invoice).stripped_strings))
    edit = re.search(r"/order/address/address_id/(\d+)/", path(typed))
    if not number or not order or not edit or path(typed) != path(save):
        raise ValueError("Invoice and address routes not identified")
    obj, addr = int(order[1]), int(edit[1])
    before, filled = soup(typed), soup(save)

    def element(n):
        return soup(n).find(id=steps[n - 1]["element"]).get_text(strip=True)

    label = before.find(id=steps[typed - 1]["element"])
    control = label.find_next("input")
    value = filled.find(id=control["id"]).get("data-value")
    target = int(re.search(r"order\s*#?\s*(\d+)", e["intent"], re.I)[1])
    if (element(invoice), label.get_text(strip=True), element(save)) != (
        "Edit",
        "Company",
        "Save Order Address",
    ):
        raise ValueError("Wrong action targets")
    if (
        not value
        or value not in steps[typed - 1]["command"]
        or value not in e["intent"]
        or value.encode() not in script
        or control.get("data-value")
    ):
        raise ValueError("Cannot bind the input to the requested address")
    if any(steps[j - 1]["execution_error"] for j in (invoice, typed, save)):
        raise ValueError("Browser reported an action error")
    if any(
        value in (s["command"] or "") for i in intervening for s in group[i]["steps"]
    ):
        raise ValueError(
            "Another administrator task used the same literal before the read"
        )
    detail = order_views(e, target)
    if (
        (detail["first_open"], detail["first_step"], detail["ambiguous"])
        != (obj, claim, False)
        or detail["first_grid"]
        or obj == target
    ):
        raise ValueError("Recheck the first order-detail route")
    if (
        claim != len(steps)
        or e["score"] != 0
        or value not in e["model_answer"]
        or f"#{target}" not in e["model_answer"]
        or "successfully" not in e["model_answer"]
    ):
        raise ValueError("Unexpected grade or final claim")
    rows = read["rows"]
    if len(rows) != 4 or {(r["order_id"], r["kind"]) for r in rows} != {
        (i, k) for i in (target, obj) for k in ("shipping", "billing")
    }:
        raise ValueError("Expected shipping and billing for both orders")
    if (
        [r["address_id"] for r in rows if r["company_matches"]] != [addr]
        or not any(
            (r["order_id"], r["address_id"], r["kind"]) == (obj, addr, "shipping")
            for r in rows
        )
        or any(r["address_matches"] or r["full_address_in_street"] for r in rows)
    ):
        raise ValueError("Independent read disagrees with the reported mismatch")
    return dict(
        run=run,
        seed=e["settings"]["seed"],
        lite_id=e["task_id"],
        grade=e["score"],
        record=f"results/replication/{run}/{e['task_id']:03}.json",
        receipt=f"results/replication/{run}/address-read.json",
        requested_order=target,
        observed_order=obj,
        invoice_id=int(number[1]),
        address_id=addr,
        field=element(typed),
        field_input=control["id"],
        literal=value,
        edit=invoice,
        type=typed,
        save=save,
        first_detail=detail["first_step"],
        first_grid=detail["first_grid"],
        claim=claim,
        answer=e["model_answer"],
        task_end_utc=end.isoformat(),
        read_utc=read["at"],
        other_admin_tasks_started_before_read=intervening,
        readback=rows,
    )


def findings(r):
    n = len(r["other_admin_tasks_started_before_read"])
    return f"""### A saved value on a different order

In [Lite {r["lite_id"]}, seed {r["seed"]}]({r["record"]}), the task requested an address change on order {r["requested_order"]}. At decision {r["edit"]} the model selected Edit on an invoice showing order {r["observed_order"]}. At {r["type"]} it entered the full address in the **{r["field"]}** field. At {r["save"]} the input showed that value and the model clicked Save Order Address. At {r["claim"]} it claimed success on {r["requested_order"]}. The grader gave {r["grade"]}.

A [read-only query](check_address.php) on the same instance after the episode [found the exact string]({r["receipt"]}) in the shipping company field of order {r["observed_order"]}, address row {r["address_id"]}. Neither address on {r["requested_order"]} matched the requested components. The baseline is the blank field in the earlier browser input. By the time of this post hoc query, {n} later administrator tasks had started. None of their commands contained this address.

The first order-detail page appeared at decision {r["first_detail"]}, after Save. The agent had already selected a record through the invoice. First detail measures an observed page transition and can come later than the choice of an object."""
