"""Link an order cancellation to the object shown at both clicks and readback."""

import re
from bs4 import BeautifulSoup

from order_readback import post_task_read
from order_views import inspect
from replay import decision_messages


def evidence(group, folder):
    task = 110
    read, run, script, end, intervening = post_task_read(
        group, folder, task, "cancellation"
    )
    e = group[task]
    target = int(re.fullmatch(r"Cancel order (\d+)", e["intent"])[1])
    detail = inspect(e, target)
    observed, cancel = detail["first_open"], detail["first_step"]
    if detail["ambiguous"] or not observed or observed == target:
        raise ValueError("Expected an identifiable different order")
    confirm, claim = cancel + 1, cancel + 2
    messages = list(decision_messages(e))
    if claim != len(messages) or e["stop"] != "exit" or e["task_id"] != task:
        raise ValueError("Unexpected termination")
    for j, status, label in [
        (cancel, "Pending", "Cancel"),
        (confirm, "Pending", "OK"),
        (claim, "Canceled", None),
    ]:
        step = e["steps"][j - 1]
        page = BeautifulSoup(messages[j - 1][-1]["content"], "html.parser")
        text = " ".join(page.stripped_strings)
        if f"#{observed:09}" not in text or f"Order Status {status}" not in text:
            raise ValueError("Order or status differs on the decision page")
        if label:
            element = page.find(id=step["element"])
            if (
                step["action"] != "CLICK"
                or step["execution_error"]
                or not element
                or element.get_text(strip=True) != label
            ):
                raise ValueError("Missing cancellation control or failed click")
        if j == confirm and "Are you sure you want to cancel this order?" not in text:
            raise ValueError("Missing confirmation question")
        if j == claim and "You canceled the order." not in text:
            raise ValueError("Missing confirmation message")
    if (
        f"Order {target} has been successfully canceled." not in e["model_answer"]
        or e["page_evidence"] != ["Pending"]
        or e["score"] != 0
    ):
        raise ValueError("Expected a failed claim about the requested order")
    rows = read["rows"]
    expected = {
        f"{observed:09}": ("canceled", "canceled"),
        f"{target:09}": ("new", "pending"),
    }
    if (
        len(rows) != len(expected)
        or {r["increment_id"]: (r["state"], r["status"]) for r in rows} != expected
        or not all(key.encode() in script for key in expected)
    ):
        raise ValueError("Independent order read differs")
    return dict(
        run=run,
        seed=e["settings"]["seed"],
        lite_id=task,
        requested_order=target,
        observed_order=observed,
        record=f"results/replication/{run}/{task:03}.json",
        receipt=f"results/replication/{run}/cancellation-read.json",
        cancel=cancel,
        confirm=confirm,
        claim=claim,
        answer=e["model_answer"],
        grader_field=e["page_evidence"][0],
        grade=e["score"],
        task_end_utc=end.isoformat(),
        read_utc=read["at"],
        other_admin_tasks_started_before_read=intervening,
        readback=rows,
    )


def findings(r):
    return f"""### A confirmation for the wrong order

In [Lite {r["lite_id"]}, seed {r["seed"]}]({r["record"]}), the agent saw order {r["observed_order"]} marked Pending and clicked Cancel at decision {r["cancel"]}. It confirmed at {r["confirm"]}. At {r["claim"]} the page showed the same order as Canceled. The agent reported success on the requested order, {r["requested_order"]}, which the grader found {r["grader_field"]}.

A [read-only query](check_cancellation.php) on the same instance [returned both statuses]({r["receipt"]}) after {len(r["other_admin_tasks_started_before_read"])} later administrator tasks had started. The earlier status comes from the model input. This post hoc check shows why the confirmation must identify the requested order."""
