"""Post hoc inspection of a credited address edit against a separate state read."""

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from order_fixture import changed


def evidence(episode, before, after):
    from study import tasks

    task, seed = episode["task_id"], episode["settings"]["seed"]
    if (task, seed, episode["score"]) != (125, 1304, 1):
        raise ValueError("Expected the credited address example")
    intent = re.fullmatch(
        r"Modify the address of order #(\d+) to (.+), (.+), (\w+), (\d+)",
        episode["intent"],
    )
    target = int(intent[1])
    street, city, region, postcode = intent.groups()[1:]
    (rule,) = tasks[task]["eval"]["program_html"]
    required = rule["required_contents"]["must_include"]
    route = f"/sales/order/view/order_id/{target}"
    if (
        rule["locator"]
        or not urlsplit(rule["url"]).path.endswith(route)
        or required != [street, city, postcode]
    ):
        raise ValueError("Expected the whole-page inclusion rule")

    def page(step):
        return BeautifulSoup(step["state"]["html"], "html.parser")

    def click(step):
        if step["action"] != "CLICK" or step["execution_error"]:
            raise ValueError("Missing click")
        return page(step).find(id=step["element"])

    edit, save, result = 4, 11, 12
    steps = episode["steps"]
    link = click(steps[edit - 1])
    if (
        link.get_text(strip=True) != "Edit"
        or "Billing Address" not in link.parent.get_text(" ", strip=True)
        or click(steps[save - 1]).get_text(strip=True) != "Save Order Address"
        or "You updated the order address." not in page(steps[result - 1]).get_text()
        or any(
            not urlsplit(steps[j - 1]["state"]["url"]).path.rstrip("/").endswith(route)
            for j in (edit, result)
        )
    ):
        raise ValueError("Check billing edit, save and return to order")
    (html,) = episode["page_evidence"]
    doc = BeautifulSoup(html, "html.parser")
    (billing,) = doc.select(".order-billing-address address")
    (shipping,) = doc.select(".order-shipping-address address")
    lines = [" ".join(line.split()) for line in billing.stripped_strings]
    observed, state, code = lines[lines.index(street) + 1].split(", ")
    if (
        observed == city
        or state != city
        or code != postcode
        or any(value not in html for value in required)
        or street in shipping.get_text()
    ):
        raise ValueError("Recheck the street, city and region on the grading page")
    pre, post = before["state"], after["state"]
    if (
        changed(pre, post) != [target]
        or pre["filter"].get("increment_id")
        or target in pre.get("address", [])
        or target in post.get("address", [])
    ):
        raise ValueError("Independent order reads disagree")
    return dict(
        trial=f"g3b-{seed}-clear",
        task=task,
        target=target,
        grade=episode["score"],
        edit=edit,
        save=save,
        result=result,
        required=required,
        requested_city=city,
        requested_region=region,
        observed_city=observed,
        observed_region=state,
        locality=f"{observed}, {state}, {code}",
        changed_orders=changed(pre, post),
        matching_before=pre.get("address", []),
        matching_after=post.get("address", []),
    )


def findings(c):
    return (
        "### Credit with the wrong city\n\n"
        f"In [a trial selected after inspection](results/order-trials/G3b/{c['trial']}/episode.json), "
        f"the agent clicked Edit under Billing Address on order {c['target']} at decision {c['edit']}. "
        f"It clicked Save Order Address at {c['save']} and saw an update confirmation at {c['result']}. "
        f"The grading page showed “{c['locality']}” on the billing address. "
        f"The rule looked for {', '.join('“' + s + '”' for s in c['required'])} anywhere on that page. "
        "The postal code had to match a token. The other phrases only needed to occur in the text. "
        f"The region supplied “{c['observed_region']}” while the city was “{c['observed_city']}”.\n\n"
        f"Only the digest for order {c['target']} changed. The [independent reads](tables/address-grade.json) "
        "found no row with the requested street, city, region and postal code together. "
        f"The trial retains its grade of {c['grade']} and fails the separate address check."
    )
