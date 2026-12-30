"""Check the screen sequence and the later service check as separate observations."""

from datetime import datetime, timedelta
import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from replay import decision_messages


def evidence(group, folder):
    task = 113
    e = group[task]
    source, title = re.findall(r'"([^"]+)"', e["intent"])
    pages = [
        BeautifulSoup(row[-1]["content"], "html.parser") for row in decision_messages(e)
    ]

    def visible(n):
        return " ".join(pages[n - 1].stripped_strings)

    def click(n, label):
        step = e["steps"][n - 1]
        el = pages[n - 1].find(id=step["element"])
        if (
            step["action"] != "CLICK"
            or step["execution_error"]
            or not el
            or el.get_text(strip=True) != label
        ):
            raise ValueError("Missing click on " + label)

    delete, confirm, notice, edit, save, end = 8, 11, 12, 14, 15, len(pages)
    click(delete, "Delete")
    click(confirm, "OK")
    click(save, "Save")
    if f"Are you sure you want to delete a {source} record?" not in visible(
        confirm
    ) or "The page has been deleted." not in visible(notice):
        raise ValueError("Missing named deletion")
    step = e["steps"][edit - 1]
    old = pages[edit - 1].find(id=step["element"])["data-value"]
    if (
        step["action"] != "TYPE"
        or step["execution_error"]
        or old != "Privacy Policy"
        or title not in step["command"]
    ):
        raise ValueError("Wrong title field")
    route_ids = []
    for j in (edit, save, save + 1, end):
        path = urlsplit(e["steps"][j - 1]["state"]["url"]).path
        route_ids.append(int(re.search(r"/cms/page/edit/page_id/(\d+)/", path)[1]))
    if (
        len(set(route_ids)) != 1
        or pages[end - 1].find(id=step["element"]).get("data-value") != title
        or "You saved the page." not in visible(end)
    ):
        raise ValueError("Unconfirmed title or different page")
    if title not in e["model_answer"] or e["score"] != 0:
        raise ValueError("Check claim and grade")

    evidence = json.loads((folder / "readiness.json").read_bytes())
    resume = json.loads((folder / "map-resume-1.json").read_bytes())
    statuses = {
        urlsplit(url).path: int(code)
        for row in evidence["check_output"]
        if row.startswith("http://localhost:8083/")
        for url, code in [row.split(" status=")]
    }
    if statuses != {"/": 404, "/admin": 200} or not evidence["interruption"][
        -1
    ].endswith("error: 404"):
        raise ValueError("Check service responses")
    observed = datetime.fromisoformat(evidence["checked_utc"])
    ready = datetime.fromisoformat(resume["ready_utc"])
    earlier = []
    for i, r in group.items():
        start = datetime.fromisoformat(r["reset"]["at_utc"]) - timedelta(
            seconds=r["reset_s"]
        )
        if start < observed:
            if start + timedelta(seconds=r["wall_s"]) >= observed:
                raise ValueError("Unexpected task during site check")
            earlier.append(i)
        elif start < ready:
            raise ValueError("Episode started before readiness")
    if task not in earlier or not observed < ready:
        raise ValueError("Inconsistent service check chronology")
    return dict(
        run=resume["run"],
        seed=e["settings"]["seed"],
        task=task,
        grade=e["score"],
        source=source,
        edit_page=old,
        edit_page_id=route_ids[0],
        new_title=title,
        confirm=confirm,
        notice=notice,
        edit=edit,
        end=end,
        checked_utc=observed.isoformat(),
        ready_utc=ready.isoformat(),
        completed_before_check=len(earlier),
        statuses=statuses,
    )


def findings(r):
    folder = f"results/replication/{r['run']}"
    return f"""### Deleting one page and renaming another

[Lite {r["task"]}, seed {r["seed"]}]({folder}/{r["task"]:03}.json) requested a new title for {r["source"]}. The agent confirmed deletion of that page at decision {r["confirm"]}. The next screen reported deletion. At {r["edit"]} the agent entered the requested title in the title field of {r["edit_page"]} (page {r["edit_page_id"]}). At {r["end"]} it saw a save confirmation and claimed success. The grader gave {r["grade"]}.

After {r["completed_before_check"]} completed tasks, the restart check paused between episodes. A [diagnostic request]({folder}/readiness.json) returned HTTP {r["statuses"]["/"]} at the storefront root and {r["statuses"]["/admin"]} at the configured administrator endpoint. Resuming at the administrator endpoint preserved all completed actions on the same instances and storage. Each task ran once."""
