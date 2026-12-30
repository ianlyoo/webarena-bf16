"""Post hoc evidence from Lite 125 browser traces and the page used for grading."""

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from order_views import inspect


def company_value(page, value):
    """Require the value on a control next to a Company label."""
    for field in page.find_all("input", attrs={"data-value": value}):
        label = field.parent.find("label")
        if label and label.get_text(strip=True) == "Company":
            return True
    return False


def address_row(e, arm, seed, task):
    match = re.fullmatch(r"Modify the address of order #(\d+) to (.+)", e["intent"])
    target, address = int(match[1]), match[2]
    (rule,) = task["eval"]["program_html"]
    route = f"/sales/order/view/order_id/{target}"
    if rule["locator"] or not urlsplit(rule["url"]).path.rstrip("/").endswith(route):
        raise ValueError("Expected a whole order page")
    (html,) = e["page_evidence"]
    parts = rule["required_contents"]["must_include"]
    if int(all(x in html for x in parts)) != e["score"]:
        raise ValueError("Check the page inclusion rule")
    trace = inspect(e, target)
    grid = trace["first_grid"]
    steps = e["steps"]
    if grid and grid["step"] > len(steps):
        grid = None
    saves, companies, returns = [], [], []
    states = [s["state"] for s in steps] + [e["final_state"]]
    for n, s in enumerate(steps, 1):
        if s["action"] != "CLICK" or s.get("execution_error"):
            continue
        page = BeautifulSoup(s["state"]["html"], "html.parser")
        node = page.find(id=s["element"])
        if not node or node.get_text(strip=True) != "Save Order Address":
            continue
        saves.append(n)
        if company_value(page, address):
            companies.append(n)
        after = states[n]
        detail = re.search(r"/sales/order/view/order_id/(\d+)/?$", urlsplit(after["url"]).path)
        text = BeautifulSoup(after["html"], "html.parser").get_text(" ", strip=True)
        if detail and "You updated the order address." in text:
            returns.append(detail[1])
    doc = BeautifulSoup(html, "html.parser")
    return dict(
        lite_id=e["task_id"], arm=arm, seed=seed, credit=e["score"], target=target,
        first_grid_at=grid["step"] if grid else None,
        first_grid_ids=" ".join(map(str, grid["rows"])) if grid else "",
        first_order=trace["first_open"], ambiguous=int(trace["ambiguous"]),
        save_at=" ".join(map(str, saves)), company_at=" ".join(map(str, companies)),
        confirmation_orders=" ".join(returns),
        **{f"{kind}_line": int(any(address in line.stripped_strings
             for line in doc.select(f".order-{kind}-address address")))
           for kind in ("billing", "shipping")},
    )
