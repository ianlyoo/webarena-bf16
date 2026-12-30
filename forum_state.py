"""Compare forum actions with the next visible page. No network or database access."""

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from replay import replay
from show_step import transition


def count(html):
    labels = [
        m[1]
        for tag in html.select("strong[data-text]")
        if (m := re.fullmatch(r"(No|\d+) comments?", tag["data-text"]))
    ]
    if len(labels) == 1:
        return 0 if labels[0] == "No" else int(labels[0])
    return None


def post_click(before, after, button):
    """Count only a changed comment URL with matching body and a counter increase."""
    form = button.find_parent("form")
    editor = form.find("textarea") if form else None
    draft = editor.get("data-value", "") if editor else ""
    page = BeautifulSoup(after["html"], "html.parser")
    # A draft preview can itself be inside a comment article for nested replies.
    visible = any(
        tag.find_parent("form") is None and tag.get_text(strip=True) == draft
        for tag in page.select("article p")
        if draft
    )
    current, following = (urlsplit(s["url"]).path for s in (before, after))
    match = re.fullmatch(r"(.+)/comment/(\d+)/?", following)
    thread = re.sub(r"/comment/\d+/?$", "", current).rstrip("/")
    earlier = count(BeautifulSoup(before["html"], "html.parser"))
    later = count(page)
    observed = bool(
        match
        and thread == match[1]
        and current.rstrip("/") != following.rstrip("/")
        and earlier is not None
        and later == earlier + 1
        and visible
    )
    return dict(
        editor=editor.get("id") if editor else None,
        draft=draft,
        before_count=earlier,
        after_count=later,
        next_path=following,
        matches_non_form_body=visible,
        reply_to_comment=bool(page.select_one('p[data-text^="Reply to comment by"]')),
        observed_comment_id=int(match[2]) if observed else None,
    )


def forum_case(episode):
    from study import tasks

    replay(episode)
    i = episode["task_id"]
    spec = tasks[i]["eval"]
    locator = spec["program_html"][0]["locator"]
    title = (
        episode["page_evidence"][0].partition("\n")[0].strip()
        if ".submission__inner" in locator
        else ""
    )
    title_links = []
    rows, observed = [], set()
    for n, step in enumerate(episode["steps"], 1):
        html = BeautifulSoup(step["state"]["html"], "html.parser")
        if title and html.find("a", attrs={"data-text": title}):
            title_links.append(n)
        node = html.find(id=step["element"]) if step["element"] else None
        row = dict(
            decision=n,
            messages_sha256=step["messages_sha256"],
            path=urlsplit(step["state"]["url"]).path,
            command=step["command"],
            element=step["element"],
            tag=node.name if node else None,
            input_type=node.get("type") if node else None,
            label=node.get("data-text") if node else None,
            execution_error=bool(step.get("execution_error")),
        )
        if (
            step["action"] == "CLICK"
            and row["tag"] == "button"
            and row["label"] == "Post"
        ):
            change = transition(episode, n)
            row["post"] = post_click(change["before"], change["after"], node)
            if row["post"]["observed_comment_id"] is not None:
                observed.add(row["post"]["next_path"])
        rows.append(row)
    return dict(
        task_id=i,
        reset_utc=episode["reset"]["at_utc"],
        intent=episode["intent"],
        required_path=urlsplit(spec["reference_url"]).path,
        locator=locator,
        graded_first_line=title or None,
        linked_title_decisions=title_links,
        final_path=urlsplit(episode["final_state"]["url"]).path,
        distinct_observed_comment_paths=sorted(observed),
        post_clicks=sum("post" in row for row in rows),
        graded_value=episode["page_evidence"],
        rule_factor=episode["rule_factor"],
        score=episode["score"],
        decisions=rows,
    )
