"""Post hoc observations of Submit clicks in the shop's contact-form draft tasks."""

from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from order_state import occurrences


def contact(state):
    if urlsplit(state["url"]).path.rstrip("/") in ("/contact", "/contact/index"):
        return BeautifulSoup(state["html"], "html.parser")


def message_length(page):
    if page is not None:
        fields = page.select("textarea")
        if len(fields) == 1:
            return len(fields[0].get("data-value", "").strip())


def notice(page):
    return page is not None and "Thanks for contacting us" in page.get_text(" ", strip=True)


def draft_row(episode, arm, seed):
    """Count fresh page confirmations only. A page cannot establish mail delivery."""
    steps = episode["steps"]
    pages = [contact(s["state"]) for s in steps] + [contact(episode["final_state"])]
    clicks, confirmed = [], []
    for i, step in enumerate(steps):
        before, after = pages[i : i + 2]
        if before is None or step["action"] != "CLICK" or step.get("execution_error"):
            continue
        target = before.find(id=str(step["element"]))
        if target is None:
            continue
        button = target if target.name == "button" else target.find_parent("button")
        if button is None or button.get("type") != "submit" or button.get_text(strip=True) != "Submit":
            continue
        clicks.append(i + 1)
        if (
            message_length(before)
            and not notice(before)
            and notice(after)
            and message_length(after) == 0
        ):
            confirmed.append(i + 1)
    length = message_length(pages[-1])
    return dict(
        lite_id=episode["task_id"],
        arm=arm,
        seed=seed,
        credit=episode["score"],
        stop=episode["stop"],
        submit_clicks=len(clicks),
        clicked_at=" ".join(map(str, clicks)),
        fresh_confirmations=len(confirmed),
        confirmed_at=" ".join(map(str, confirmed)),
        final_message_chars=length if length is not None else "",
    )


def drafts(group, arm, seed):
    for i, episode in sorted(group.items()):
        text = episode["intent"].lower()
        if "contact us" in text and ("draft" in text or "don't submit" in text):
            yield draft_row(episode, arm, seed)


def refund_inputs(episode, arm, seed, task):
    """Locate the two reference strings before and during contact-form edits."""
    (target,) = task["eval"]["program_html"]
    *_, order, price = target["required_contents"]["fuzzy_match"]
    (draft,) = episode["page_evidence"]
    edits = []
    for n, step in enumerate(episode["steps"], 1):
        if step["action"] != "TYPE" or step.get("execution_error"):
            continue
        page = contact(step["state"])
        if page is not None and page.find("textarea", id=str(step["element"])) is not None:
            edits.append(n)
    for field, value in (("order", order), ("price", price)):
        seen = occurrences(episode, value)
        yield dict(
            lite_id=episode["task_id"], arm=arm, seed=seed, field=field, literal=value,
            html_at=" ".join(map(str, seen["in_current_html"])),
            edit_at=" ".join(map(str, edits)),
            in_edit_input_at=" ".join(str(n) for n in edits if n in seen["in_messages"]),
            in_graded_text=int(value in draft), credit=episode["score"],
        )
