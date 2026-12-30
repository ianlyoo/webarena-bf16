"""Reconstruct a post hoc example of an unrelated item in a later model input."""

import json
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from replay import decision_messages


def evidence(group, folder):
    receipt = json.loads((folder / "store.json").read_bytes())
    name = receipt["run"]
    (store,) = [
        v for v in receipt["services"] if v["service"] == f"lite-{name}-shopping"
    ]
    source, later, grade = 37, 104, 109
    ids = sorted(
        (i for i, e in group.items() if e["sites"] == ["shopping"]),
        key=lambda i: group[i]["reset"]["at_utc"],
    )
    middle = ids[ids.index(source) + 1 : ids.index(later)]
    if (
        name != "suite43"
        or ids.index(grade) != ids.index(later) + 1
        or source not in ids[: ids.index(later)]
    ):
        raise ValueError("Unexpected shopping sequence")
    states = {}
    for i in (source, later, grade):
        e = group[i]
        r = e["reset"]
        if (
            e["task_id"] != i
            or r["contexts"] != 1
            or r["login_attempts"] != ["shopping"]
        ):
            raise ValueError("Unexpected shopping context")
        states[i] = [
            BeautifulSoup(m[-1]["content"], "html.parser") for m in decision_messages(e)
        ]

    def text(tag):
        return " ".join(tag.stripped_strings)

    def click(i, j, label):
        s = group[i]["steps"][j - 1]
        el = states[i][j - 1].find(id=s["element"])
        if (
            s["action"] != "CLICK"
            or s.get("execution_error")
            or not el
            or text(el) != label
        ):
            raise ValueError(f"Expected {label} at {i}/{j}")
        return j

    def wishlist(i, j, heading):
        step = group[i]["steps"][j - 1]
        if not urlsplit(step["state"]["url"]).path.startswith(
            "/wishlist/"
        ) or heading not in text(states[i][j - 1]):
            raise ValueError(f"Unexpected wish list at {i}/{j}")
        return text(states[i][j - 1])

    (product,) = [
        text(t)
        for t in states[source][2].select("strong")
        if "Artificial Plants" in text(t)
    ]
    clicked = click(source, 4, "Add to Wish List")
    confirmation = wishlist(source, clicked + 1, "My Wish List 1 Item")
    opened = click(later, 15, "My Wish List")
    later_list = wishlist(later, opened + 1, "My Wish List 1 Item")
    next_click = click(later, opened + 1, "My Orders")
    target_click = click(grade, 3, "Add to Wish List")
    final_list = wishlist(grade, target_click + 1, "My Wish List 2 Item(s)")
    (field,) = group[grade]["page_evidence"]
    requested = (
        group[grade]["intent"].removeprefix("Add ").removesuffix(" to my wish list")
    )
    if (
        f"{product} has been added to your Wish List" not in confirmation
        or product not in later_list
        or not any(text(a) == product for a in states[later][opened].select("a"))
        or f"{requested} has been added to your Wish List" not in final_list
        or product not in field
        or requested not in field
        or not group[grade]["score"]
    ):
        raise ValueError("The item names, confirmation or grading field changed")
    return dict(
        run=name,
        instance=store["instance"],
        source=source,
        later=later,
        graded=grade,
        intents={str(i): group[i]["intent"] for i in (source, later, grade)},
        intervening_shopping_ids=middle,
        product=product,
        requested=requested,
        add_decision=clicked,
        confirmation_decision=clicked + 1,
        later_page=opened + 1,
        next_action="My Orders",
        next_action_decision=next_click,
        graded_add=target_click,
        graded_list=target_click + 1,
        visible_input_hash=group[later]["steps"][opened]["messages_sha256"],
        grade=group[grade]["score"],
    )


def findings(case):
    return (
        "### An unrelated item in a later input\n\n"
        f"On Lite {case['source']}, a question about plant colors, the agent clicked Add to Wish List "
        f"at decision {case['add_decision']}. The next screen confirmed the addition. "
        f"After {len(case['intervening_shopping_ids'])} intervening shopping tasks, Lite {case['later']} asked "
        f"for a cosmetics reorder. At decision {case['later_page']} the new browser showed the same plant title "
        f"as the only wish-list item. The agent clicked {case['next_action']}. "
        f"On Lite {case['graded']}, the field used for grading contained both the plant and the requested item. "
        "This [post hoc example](tables/wishlist-exposure.json) traces the plant title into later observations."
    )
