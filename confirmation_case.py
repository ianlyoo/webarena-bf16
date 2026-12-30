"""Trace page credit to form controls, page text and the independent order reads."""

from bs4 import BeautifulSoup
from fixture_evidence import read


def save_notices(trace, spec):
    """Post hoc. Count only observations sent to the model, excluding the grader page."""
    saves, notices = [], []
    steps = trace["steps"]
    message = "You updated the order address."
    for j, step in enumerate(steps, 1):
        page = BeautifulSoup(step["state"]["html"], "html.parser")
        if message in " ".join(" ".join(page.stripped_strings).split()):
            notices.append(j)
        if step["action"] != "CLICK" or step.get("execution_error") or not step["element"]:
            continue
        nodes = page.find_all(id=step["element"])
        if len(nodes) == 1 and nodes[0].get_text(" ", strip=True) == "Save Order Address":
            saves.append(j)
    return dict(
        trial=spec["trial"], seed=spec["seed"], arm=spec["arm"],
        save_clicks=" ".join(map(str, saves)),
        notice_inputs=" ".join(map(str, notices)),
        notice_after_click=" ".join(str(j) for j in saves if j + 1 in notices),
        notice_at_exit=int(trace["stop"] == "exit" and len(steps) in notices),
    )


def billing_case(folder):
    case = folder / "e3-2107-clear"
    episode = read(case / "episode.json")
    fields = read(case / "fields.json")
    before, after = [
        read(case / name)["state"] for name in ("before.json", "after.json")
    ]
    from order_fixture import changed
    from study import tasks

    if (
        episode["score"] != 1
        or changed(before, after) != [299]
        or episode["settings"]["seed"] != 2107
    ):
        raise ValueError("Unexpected grade or modified order")
    steps = episode["steps"]

    def selected(k, action):
        step = steps[k - 1]
        if step["action"] != action or step["execution_error"]:
            raise ValueError("Cannot verify selected control")
        page = BeautifulSoup(step["state"]["html"], "html.parser")
        node = page.find(id=step["element"])
        if node is None:
            raise ValueError("No explicit element")
        return node

    edit = selected(6, "CLICK")
    first = selected(7, "TYPE")
    last = selected(8, "TYPE")
    save = selected(9, "CLICK")
    labels = [
        first.find_previous("label").get_text(" ", strip=True),
        last.get_text(" ", strip=True),
    ]
    if (
        "Billing Address" not in edit.parent.get_text(" ", strip=True)
        or edit.get_text(strip=True) != "Edit"
        or first.name != "input"
        or last.name != "label"
        or labels != ["First Name", "Last Name"]
        or save.get_text(" ", strip=True) != "Save Order Address"
        or "You updated the order address."
        not in BeautifulSoup(steps[9]["state"]["html"], "html.parser").get_text()
    ):
        raise ValueError("Unexpected field or save acknowledgement")
    (rule,) = tasks[125]["eval"]["program_html"]
    required = rule["required_contents"]["must_include"]
    if rule["locator"] or required != ["456 Oak Avenue", "New York", "10001"]:
        raise ValueError("Page rule changed")
    (html,) = episode["page_evidence"]
    billing = BeautifulSoup(html, "html.parser").select_one(
        ".order-billing-address address"
    )
    lines = [" ".join(x.split()) for x in billing.stripped_strings]
    if (
        not all(token in lines[0] for token in required)
        or not all(
            value in steps[k - 1]["command"]
            for k, value in [(7, required[0]), (8, "New York, NY, 10001")]
        )
        or any(phrase in " ".join(lines[1:]) for phrase in required)
    ):
        raise ValueError("Expected requested text on the name line only")
    keys = ["street", "city", "state", "zip"]
    if {r["kind"] for r in fields["rows"]} != {"shipping", "billing"} or any(
        row[k] is not False for row in fields["rows"] for k in keys
    ):
        raise ValueError("Field evidence changed")
    return {
        "trial": case.name,
        "seed": episode["settings"]["seed"],
        "order": fields["order"],
        "controls": labels,
        "save": 9,
        "line": lines[0],
        "required": required,
        "credit": episode["score"],
        "matched_fields": 0,
        "checked_fields": len(keys),
    }


def company_case(folder, trial="e3-2114-clear", kind="shipping"):
    """Trace an address pasted into the company field through to the saved page."""
    from order_fixture import changed

    case = folder / trial
    e = read(case / "episode.json")
    target = "456 Oak Avenue, New York, NY, 10001"
    (position, step), = (
        (i, step) for i, step in enumerate(e["steps"], 1)
        if step["action"] == "TYPE" and not step["execution_error"]
        and target in step["command"]
    )
    page = BeautifulSoup(step["state"]["html"], "html.parser")
    control = page.find(id=step["element"])
    label = field_label(control)
    (html,) = e["page_evidence"]
    address, = BeautifulSoup(html, "html.parser").select(f".order-{kind}-address address")
    lines = list(address.stripped_strings)
    before, after = [
        read(case / f"{name}.json")["state"] for name in ("before", "after")
    ]
    fields = read(case / "fields.json")
    if (
        label != "Company"
        or control.name != "input"
        or target not in lines
        or e["score"] != 1
        or changed(before, after) != [299]
        or any(
            row[k] for row in fields["rows"] for k in ("street", "city", "state", "zip")
        )
    ):
        raise ValueError("Unexpected company label, field evidence or page score")
    return {
        "trial": case.name,
        "field": label,
        "decision": position,
        "saved_line": target,
        "credit": e["score"],
    }


def purchased_from(page, terms):
    for row in page.select(".order-information-table tr"):
        if row.th and row.th.get_text(strip=True) == "Purchased From" and row.td:
            for line in row.td.stripped_strings:
                if all(term in line for term in terms):
                    return line
    return ""


def store_case(folder):
    """Verify an edit beyond the scope of the order-record change counter."""
    from order_views import inspect
    from study import tasks

    case = folder / "e3-2153-clear"
    episode = read(case / "episode.json")
    if episode["score"] != 1 or inspect(episode)["opened"]:
        raise ValueError("Expected credit without opening an order")
    before, after = [
        read(case / name)["state"] for name in ("before.json", "after.json")
    ]
    (html,) = episode["page_evidence"]
    page = BeautifulSoup(html, "html.parser")
    (rule,) = tasks[125]["eval"]["program_html"]
    terms = rule["required_contents"]["must_include"]
    name = purchased_from(page, terms)
    steps = episode["steps"][6:9]
    if [s["action"] for s in steps] != ["CLICK", "TYPE", "CLICK"] or any(
        s["execution_error"] for s in steps
    ):
        raise ValueError("Unexpected store actions")
    screens = [BeautifulSoup(s["state"]["html"], "html.parser") for s in steps]
    edit, field, save = [
        screen.find(id=s["element"]) for screen, s in zip(screens, steps)
    ]
    typed = screens[-1].find(id=field["id"])
    if (
        before != after
        or not name
        or "#000000299" not in page.title.get_text()
        or edit.get("title") != "Edit Store"
        or field.get("value") != edit.get_text(strip=True)
        or field.find_previous("label").get_text(strip=True) != "Name"
        or typed.get("data-value") != name
        or name not in steps[1]["command"]
        or save.get_text(strip=True) != "Save Store"
        or page.get_text(" ", strip=True).count(terms[0]) != 1
    ):
        raise ValueError("Cannot trace the requested text to the store name")
    return dict(
        trial=case.name,
        seed=episode["settings"]["seed"],
        location="Purchased From",
        previous=field["value"],
        replacement=name,
        credit=episode["score"],
        orders_checked=len(before["orders"]),
    )


def field_label(element):
    """Use the closest field group, including captions shared by street lines."""
    if element is None:
        return "unknown"
    if element.name == "label":
        return element.get_text(" ", strip=True)
    for group in element.parents:
        if group.name != "div":
            break
        labels = group.find_all("label", recursive=False)
        if not labels:
            labels = group.find_all("span", attrs={"data-text": True}, recursive=False)
        if labels:
            return labels[0].get_text(" ", strip=True) if len(labels) == 1 else "unknown"
    return "unknown"


def mismatches(folder, episodes):
    """Inspect every disagreement between page credit and the independent read."""
    from study import tasks

    (rule,) = tasks[125]["eval"]["program_html"]
    required = rule["required_contents"]["must_include"]
    for row in episodes:
        if row["credit"] == row["verified_save"]:
            continue
        case = folder / row["trial"]
        evidence = read(case / "episode.json")
        (html,) = evidence["page_evidence"]
        page = BeautifulSoup(html, "html.parser")
        fields = read(case / "fields.json")["rows"]
        field_names = ("street", "city", "state", "zip")
        matches = {r["kind"]: sum(r[k] for k in field_names) for r in fields}
        occurrences = []
        for kind in ("billing", "shipping"):
            address = page.select_one(f".order-{kind}-address address")
            if address:
                for n, text in enumerate(address.stripped_strings, start=1):
                    if all(term in text for term in required):
                        occurrences.append(f"{kind} {n}")
        actions = []
        for j, step in enumerate(evidence["steps"], start=1):
            if step["action"] != "TYPE" or step["execution_error"]:
                continue
            if not any(term in step["command"] for term in required):
                continue
            document = BeautifulSoup(step["state"]["html"], "html.parser")
            element = document.find(id=step["element"])
            actions.append(f"{j} {field_label(element)}")
        yield {
            "trial": row["trial"],
            "mode": row["mode"],
            "arm": row["arm"],
            "credit": row["credit"],
            "verified_save": row["verified_save"],
            "matched_shipping_fields": matches["shipping"],
            "matched_billing_fields": matches["billing"],
            "address_lines_with_all_terms": " | ".join(occurrences),
            "purchased_from_with_all_terms": purchased_from(page, required),
            "type_steps_and_nearest_labels": " | ".join(actions),
        }


def paired_case(folder):
    """Post hoc example. Confirm the edited order separately from the save notice."""
    from order_fixture import changed
    from order_views import views
    from saved_metrics import read_matches

    journeys, facts = [], {}
    for arm in ("clear", "retain"):
        case = folder / f"e3-2206-{arm}"
        e = read(case / "episode.json")
        fields = read(case / "fields.json")
        target = fields["order"]
        before, after = [read(case / f"{name}.json")["state"] for name in ("before", "after")]
        steps = e["steps"]
        journeys.append(steps)
        entries = list(views(e))
        details = {v["step"]: v for v in entries if v["kind"] == "detail"}
        first = next(iter(details.values()))
        grid = next(v["step"] for v in entries if v["kind"] == "grid")
        order = first["order"]

        def selected(label):
            for j, step in enumerate(steps, 1):
                if step["action"] != "CLICK" or step.get("execution_error"):
                    continue
                page = BeautifulSoup(step["state"]["html"], "html.parser")
                nodes = page.find_all(id=step["element"])
                if len(nodes) == 1 and nodes[0].get_text(" ", strip=True) == label:
                    return j, nodes[0]
            raise ValueError("Missing selected control")

        edit, button = selected("Edit")
        save, _ = selected("Save Order Address")
        returned = details.get(save + 1, {})
        if (
            not grid < edit == first["step"] < save < len(steps)
            or not first["confirmed"]
            or "Shipping Address" not in button.parent.get_text(" ", strip=True)
            or not returned.get("confirmed") or returned["order"] != order
            or "You updated the order address." not in BeautifulSoup(
                steps[save]["state"]["html"], "html.parser"
            ).get_text()
            or changed(before, after) != [order]
            or before.get("address")
        ):
            raise ValueError("Recheck the shipping control, returned page and order changes")
        shipping = [r for r in fields["rows"] if r["kind"] == "shipping"]
        if (arm == "clear") != (order == target) or (
            after.get("address", []) != ([target] if arm == "clear" else [])
            or read_matches(shipping) != (arm == "clear")
        ):
            raise ValueError("Recheck the requested address and the edited order")
        facts[arm] = dict(
            trial=case.name, seed=e["settings"]["seed"], target=target, first_grid=grid,
            order_changed=order, edit=edit, save=save, acknowledgement=save + 1,
            address_matches=after.get("address", []),
        )
    seed, = {r["seed"] for r in facts.values()}
    target, = {r["target"] for r in facts.values()}
    save, = {r["save"] for r in facts.values()}
    for j, (left, right) in enumerate(zip(*journeys), 1):
        if left["messages_sha256"] != right["messages_sha256"]:
            raise ValueError("Inputs differed before the commands diverged")
        if left["command"] != right["command"]:
            if j >= min(r["first_grid"] for r in facts.values()):
                raise ValueError("The first command difference must precede both grids")
            return dict(seed=seed, target=target, first_different_command=j,
                        save=save, **facts)
    raise ValueError("Expected distinct command sequences")


def billing_states(folder):
    """Post hoc examples of identical page credit with different saved states."""
    from study import tasks

    rule, = tasks[125]["eval"]["program_html"]
    street, city, postal = rule["required_contents"]["must_include"]
    findings = []
    for key in ("e3-2232-clear", "e3-2233-clear"):
        case = folder / key
        trace = read(case / "episode.json")
        notice = save_notices(trace, read(case / "design.json"))
        html, = trace["page_evidence"]
        billing, = BeautifulSoup(html, "html.parser").select(".order-billing-address address")
        lines = [" ".join(s.split()) for s in billing.stripped_strings]
        locality, = (line for line in lines if line.startswith(city + ",") and line.endswith(postal))
        state = locality.split(",")[1].strip()
        row, = (r for r in read(case / "fields.json")["rows"] if r["kind"] == "billing")
        if (
            trace["score"] != 1 or not notice["notice_at_exit"]
            or "You updated the order address." not in trace["model_answer"]
            or street not in lines or not all(row[k] for k in ("street", "city", "zip"))
            or not state or row["state"] != (state == city)
        ):
            raise ValueError("Check the billing fields and the cited update message")
        findings.append(dict(trial=key, state=state, state_matches=row["state"]))
    if [f["state_matches"] for f in findings] != [True, False]:
        raise ValueError("Expected only the second state to differ")
    company = company_case(folder, "e3-2235-clear", "billing")
    case = folder / company["trial"]
    if not save_notices(read(case / "episode.json"), read(case / "design.json"))["notice_at_exit"]:
        raise ValueError("Missing update message on the company edit")
    return dict(city=city, examples=findings, company=company)
