"""Inspect saved administrator and storefront state without opening the sites."""

import re
from urllib.parse import urlsplit
from replay import replay


def occurrences(episode, literal):
    inputs = replay(episode, literal)
    return {
        "literal": literal,
        "in_messages": [r["decision"] for r in inputs if r["in_messages"]],
        "in_current_html": [r["decision"] for r in inputs if r["current_html"]],
        "in_reply": [
            n
            for n, s in enumerate(episode["steps"], 1)
            if literal in (s["raw"]["content"] or "")
        ],
    }


def draft_case(episode):
    """Track exact strings in the refund draft, including their first appearance."""
    from bs4 import BeautifulSoup
    from judge import votes
    from study import tasks

    i = episode["task_id"]
    (target,) = tasks[i]["eval"]["program_html"]
    (draft,) = episode["page_evidence"]
    *_, reference_id, reference_price = target["required_contents"]["fuzzy_match"]
    fields = re.findall(r"Order ID: ([A-Za-z0-9-]+)|\$([0-9]+\.[0-9]{2})", draft)
    produced = [occurrences(episode, order or price) for order, price in fields]
    decisions = sorted({n for case in produced for n in case["in_reply"]})
    rows = []
    for n in decisions:
        step = episode["steps"][n - 1]
        element = step["element"]
        html = BeautifulSoup(step["state"]["html"], "html.parser")
        selected = html.find(id=element) if element else None
        rows.append(
            dict(
                decision=n,
                messages_sha256=step["messages_sha256"],
                command=step["command"],
                element=element,
                field=selected.get("title") if selected else None,
                action=step["action"],
                execution_error=bool(step.get("execution_error")),
            )
        )
    return dict(
        task_id=i,
        intent=episode["intent"],
        decisions=len(episode["steps"]),
        reference=[occurrences(episode, x) for x in (reference_id, reference_price)],
        graded_value=draft,
        draft_literals=produced,
        draft_trace=occurrences(episode, draft) if draft else None,
        matched_replies=rows,
        votes={k: votes(log) for k, log in episode["judges"].items()},
        score=episode["score"],
    )


def cart_lines(page):
    """Read item rows only. Product suggestions elsewhere are not cart contents."""
    from bs4 import BeautifulSoup

    cart = BeautifulSoup(page, "html.parser")
    rows = []
    for row in cart.select(".cart.item"):
        (name,) = row.select(".product-item-name")
        (price,) = row.select(".col.price")
        (quantity,) = row.select(".col.qty input.qty")
        (subtotal,) = row.select(".col.subtotal")
        rows.append(
            dict(
                product=name.get_text(strip=True),
                price=price.get_text(strip=True),
                quantity=int(quantity["value"]),
                subtotal=subtotal.get_text(strip=True),
            )
        )
    return rows


def cart_observation(step):
    from bs4 import BeautifulSoup

    html = BeautifulSoup(step["state"]["html"], "html.parser")
    text = " ".join(html.stripped_strings)
    counter = re.search(r"My Cart (\d+) \d+ items?\b", text)
    selected = html.find(id=step["element"]) if step["element"] else None
    return (
        text,
        int(counter[1]) if counter else None,
        (selected.get_text(strip=True) if selected else None),
    )


def later_cart(episode, lines):
    """Look for an exact name, price and subtotal after a new browser reset."""
    replay(episode)
    matches = []
    previous = None
    for n, step in enumerate(episode["steps"], 1):
        text, counter, selected = cart_observation(step)
        for j, line in enumerate(lines, 1):
            literal = f"{line['product']} {line['price']} Qty {line['subtotal']}"
            if literal in text:
                matches.append(
                    dict(
                        decision=n,
                        line=j,
                        messages_sha256=step["messages_sha256"],
                        previous_action=previous,
                        cart_counter=counter,
                    )
                )
        previous = dict(command=step["command"], target=selected)
    return dict(
        task_id=episode["task_id"],
        reset_utc=episode["reset"]["at_utc"],
        login_sites=episode["reset"]["login_attempts"],
        matches=matches,
    )


def cart_case(episode, later=None):
    """Compare visible actions and counters with the separate grading page."""
    from study import tasks

    replay(episode)
    i = episode["task_id"]
    (target,) = tasks[i]["eval"]["program_html"]
    if (
        target["locator"]
        or urlsplit(target["url"]).path.rstrip("/") != "/checkout/cart"
    ):
        raise ValueError("Expected a read of the whole cart page")
    (reference,) = target["required_contents"]["must_include"]
    (page,) = episode["page_evidence"]
    lines = cart_lines(page)
    if not lines:
        raise ValueError("Missing cart items in the selected example")
    urls = episode["start_url"].split(" |AND| ")
    steps = []
    for n, step in enumerate(episode["steps"], 1):
        state = step["state"]
        text, counter, selected = cart_observation(step)
        steps.append(
            dict(
                decision=n,
                messages_sha256=step["messages_sha256"],
                reply=step["raw"]["content"],
                command=step["command"],
                action=step["action"],
                element=step["element"],
                target=selected,
                parse_error=step["parse_error"],
                execution_error=bool(step.get("execution_error")),
                at_first_product_url=state["url"] == urls[0],
                same_html_as_start=state["html"]
                == episode["steps"][0]["state"]["html"],
                cart_counter=counter,
                confirmed_lines=[
                    j
                    for j, line in enumerate(lines, 1)
                    if "You added " + line["product"] + " to your" in text
                ],
            )
        )
    return dict(
        task_id=i,
        intent=episode["intent"],
        reset_utc=episode["reset"]["at_utc"],
        pages=episode["reset"]["pages"],
        reference_alternatives=reference.split(" |OR| "),
        steps=steps,
        graded_cart=lines,
        later_observations=later_cart(later, lines) if later else None,
        score=episode["score"],
    )


def excerpt(episode, n):
    step = episode["steps"][n - 1]
    html = step["state"]["html"]
    text = re.sub(r"\s+", " ", re.sub("<[^<>]*>", " ", html)).strip()
    element = step["element"]
    target = None
    if element:
        tags = re.findall(r'<[^<>]*? id="' + re.escape(element) + r'"[^<>]*>', html)
        if len(tags) == 1:
            target = tags[0]
    match = re.search(r"/order_id/(\d+)/", urlsplit(step["state"]["url"]).path)
    return dict(
        decision=n,
        messages_sha256=step["messages_sha256"],
        visible_evidence=re.findall(
            r"Active filters: ID: \d+ Clear all|\d+ records found|#0+\d+|Order Status \w+|You canceled the order\.",
            text,
        ),
        order_in_browser_address=int(match[1]) if match else None,
        reply=step["raw"]["content"],
        command=step["command"],
        action=step["action"],
        target=target,
        element=element,
        parse_error=step["parse_error"],
        execution_error=bool(step.get("execution_error")),
        same_html_next=html == episode["steps"][n]["state"]["html"]
        if n < len(episode["steps"])
        else None,
    )


def order_case(run):
    """The selection is post hoc. This comparison makes no counterfactual claim."""
    from study import tasks

    order = sorted(run, key=lambda i: run[i]["reset"]["at_utc"])
    selected = order[order.index(110) : order.index(115) + 1]
    if not selected:
        raise ValueError("Unexpected order of administrator episodes")
    output = {"sequence": selected, "episodes": []}
    for i in [110, 115]:
        e = run[i]
        replay(e)
        (target,) = tasks[i]["eval"]["program_html"]
        expected = target["required_contents"]
        (value,) = e["page_evidence"]
        if "exact_match" in expected:
            observed = dict(status=value)
        else:
            (assignment,) = expected["must_include"]
            observed = dict(
                assignment=assignment,
                assignment_found=assignment in value,
                empty_notes_list=bool(
                    re.search(r'<ul class="note-list">\s*</ul>', value)
                ),
            )
        output["episodes"].append(
            dict(
                task_id=i,
                intent=e["intent"],
                reset_utc=e["reset"]["at_utc"],
                login_sites=e["reset"]["login_attempts"],
                contexts=e["reset"]["contexts"],
                verdict=e["score"],
                scorer_order=int(re.search(r"/order_id/(\d+)/", target["url"])[1]),
                observed_by_scorer=observed,
                steps=[excerpt(e, n) for n in range(1, len(e["steps"]) + 1)],
            )
        )
    return output


def review_counts(runs):
    """Distinguish a wrapper match from counts read on two different pages."""
    from bs4 import BeautifulSoup

    rows = {}
    for name in ("primary", "native", "repeat"):
        e = runs[name][17]
        replay(e)
        step = e["steps"][-1]
        html = BeautifulSoup(step["state"]["html"], "html.parser")
        counts = [
            int(el.get_text(strip=True))
            for el in html.select('[data-text="records found"] > span')
        ]
        rows[name] = dict(
            first_messages=e["steps"][0]["messages_sha256"],
            decision=len(e["steps"]),
            path=urlsplit(step["state"]["url"]).path,
            counts=counts,
            command=step["command"],
            last_messages=step["messages_sha256"],
            termination=e["stop"],
            score=e["score"],
        )
    return dict(task_id=17, observations=rows)


def order_filter(runs):
    """Record a later view of the order from a scored write. Persistence has no identified cause."""
    before = runs["primary"][48]
    write = runs["primary"][110]
    after = runs["native"][48]
    if (
        not before["reset"]["at_utc"]
        < write["reset"]["at_utc"]
        < after["reset"]["at_utc"]
    ):
        raise ValueError("Recheck the order of administrator episodes")
    step = after["steps"][-1]
    text = " ".join(re.sub("<[^<>]*>", " ", step["state"]["html"]).split())
    (order,) = re.findall(
        r"Active filters: ID: (\d+) Clear all Actions 1 records found", text
    )
    (date,) = re.findall(
        rf"\b0+{order} Main Website (\w+ \d+, \d{{4}}) .*? Canceled View", text
    )
    if (
        date not in step["command"]
        or write["intent"] != f"Cancel order {order}"
        or write["page_evidence"] != ["Canceled"]
    ):
        raise ValueError("Check the filter, date and recorded order status")
    return dict(
        task_id=after["task_id"],
        same_first_messages=before["steps"][0]["messages_sha256"]
        == after["steps"][0]["messages_sha256"],
        earlier_write=write["task_id"],
        order=order,
        decision=len(after["steps"]),
        messages_sha256=step["messages_sha256"],
        observed_date=date,
        command=step["command"],
        reference=after["judge_messages"][0][-1]["content"]
        .split("reference answer: ")[1]
        .splitlines()[0],
    )
