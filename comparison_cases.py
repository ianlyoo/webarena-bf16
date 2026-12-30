"""Trace the two gains in the matched thinking comparison from saved observations."""

import re
from urllib.parse import urlsplit


def graph(e):
    last = e["steps"][-1]
    path = urlsplit(last["state"]["url"]).path
    text = " ".join(re.sub("<[^<>]*>", " ", last["state"]["html"]).split())
    project, branch = path.split("/-/graphs/")
    name = project.rsplit("/", 1)[-1]
    match = re.search(r"with (\d+) commits", last["command"])
    if not match or name + " Contributors" not in text:
        raise ValueError("Inspect the selected project and chart")
    if not re.search(rf"\b{match[1]} commits\b", text):
        raise ValueError("Commit count missing from submitted observation")
    return dict(
        project=name,
        branch=branch,
        observed_commits=int(match[1]),
        command=last["command"],
        decision=len(e["steps"]),
        messages_sha256=last["messages_sha256"],
        score=e["score"],
    )


def sidebar(e, required):
    (value,) = e["page_evidence"]
    return dict(
        final_path=urlsplit(e["final_state"]["url"]).path,
        selected_by_scorer=value,
        contains_name=required in value,
        decisions_with_search_result=[
            i
            for i, s in enumerate(e["steps"], 1)
            if "Search Results" in s["state"]["html"] and required in s["state"]["html"]
        ],
        decisions_with_missing_way=[
            i
            for i, s in enumerate(e["steps"], 1)
            if re.search(r"way #\d+ could not be found", s["state"]["html"])
        ],
        stop=e["stop"],
        score=e["score"],
    )


def gain_cases(primary, native):
    import study

    graphs = study.tasks[73]
    venue = study.tasks[87]
    (person,) = graphs["eval"]["reference_answers"]["fuzzy_match"]
    (check,) = venue["eval"]["program_html"]
    (required,) = check["required_contents"]["must_include"]
    out = []
    for task in (graphs, venue):
        i = task["task_id"]
        a, b = primary[i], native[i]
        if (a["score"], b["score"]) != (0, 1):
            raise ValueError("Inspect thinking comparison gains")
        row = dict(
            task_id=i,
            intent=task["intent"],
            same_first_messages=a["steps"][0]["messages_sha256"]
            == b["steps"][0]["messages_sha256"],
        )
        if task is graphs:
            row.update(reference=person, primary=graph(a), native=graph(b))
            line = f"{person} {row['native']['observed_commits']} commits"
            chart = " ".join(
                re.sub("<[^<>]*>", " ", b["steps"][-1]["state"]["html"]).split()
            )
            if line not in chart or person not in row["native"]["command"]:
                raise ValueError("Check contributor name")
        else:
            row.update(
                check=check,
                required_name=required,
                primary=sidebar(a, required),
                native=sidebar(b, required),
            )
            if not (
                row["native"]["selected_by_scorer"].startswith("Search Results")
                and row["native"]["final_path"] == "/search"
                and row["native"]["contains_name"]
                and all(
                    row[k]["decisions_with_missing_way"]
                    and row[k]["decisions_with_search_result"]
                    for k in ("primary", "native")
                )
            ):
                raise ValueError("Check venue search and detail responses")
        out.append(row)
    return out
