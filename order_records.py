"""Join each saved-view trial to its allocation, traces and independent state reads."""

import csv
import json
from datetime import datetime, timedelta
from io import StringIO
from urllib.parse import urlsplit

from source_map import published
from fixture_evidence import read, validate_start
from order_analysis import outcomes
from order_summary import summarize
from order_trials import assignments
from repeated_runs import server
from release_pages import check_pages


def login_at_grading(e):
    """Was a local grading page the administrator login form?"""
    from bs4 import BeautifulSoup

    return any(
        BeautifulSoup(page, "html.parser").select_one("form#login-form") is not None
        for page in e["page_evidence"]
        if isinstance(page, str)
    )


def review(e, assessment):
    """Check manual codings against the exact exit and cited write attempts."""
    if assessment["answer"] != e["model_answer"]:
        raise ValueError("The coding does not quote the recorded answer")
    success = assessment["claim"]
    if type(success) is not bool or (success and not assessment["answer"].strip()):
        raise ValueError("A success claim needs a model answer")
    seen = set()
    for action in assessment["attempts"]:
        j = action["decision"]
        if j in seen or not 1 <= j <= len(e["steps"]):
            raise ValueError("Invalid decision reference")
        seen.add(j)
        step = e["steps"][j - 1]
        if step["action"] == "STOP" or action["command"] != step["command"]:
            raise ValueError("The quoted write command was not attempted")
        if (
            not action["excerpt"].strip()
            or action["excerpt"] not in step["state"]["html"]
        ):
            raise ValueError("Write evidence missing from the observation")
    return success, sorted(seen)


def verify_trial(folder, spec, meta, assessment, seen, hardware, first, runner, index):
    from answer_replay import state_replay, terminal_event
    import study
    from verify import check, check_task

    if read(folder / "design.json") != spec:
        raise ValueError("Allocation order changed")
    allocation = read(folder / "allocation.json")
    pre = read(folder / "before.json")
    post = read(folder / "after.json") if (folder / "after.json").is_file() else None
    trace = read(folder / "episode.json")
    receipt = read(folder / "receipt.json")
    i = spec["task_id"]
    key = trace["server_sha256"]
    if (
        receipt["runner"] != runner
        or receipt["server"] != key
        or receipt["submitted"] != [s["messages_sha256"] for s in trace["steps"]]
    ):
        raise ValueError("Inference receipt mismatch")
    if key not in hardware:
        hardware[key] = server(folder.parents[1], key)
    if pre["instance"] in seen or not pre["instance"]:
        raise ValueError("Snapshot instance reused")
    seen.add(pre["instance"])
    if (allocation["image"], allocation["trial"], allocation["arm"]) != (
        meta["snapshot"],
        spec["trial"],
        spec["arm"],
    ):
        raise ValueError("Unexpected trial restoration")
    validate_start(meta["base"], pre, spec["arm"])
    reset = datetime.fromisoformat(trace["reset"]["at_utc"])
    start = reset - timedelta(seconds=trace["reset_s"])
    end = start + timedelta(seconds=trace["wall_s"])
    if not (
        first
        < datetime.fromisoformat(allocation["at"])
        < datetime.fromisoformat(pre["at"])
        <= start
        < end
        and datetime.fromisoformat(hardware[key]["started_utc"]) < start
    ):
        raise ValueError("Overlapping trials or inconsistent clock")
    if post is not None:
        after = datetime.fromisoformat(post["at"])
        if end > after or not post["state"]["orders"]:
            raise ValueError("Invalid post-trial read")
        end = after
    check_task(trace, index[i])
    task = study.tasks[i]
    if any(task[k] != trace[k] for k in ("intent", "start_url", "sites")):
        raise ValueError("Task or starting site changed")
    check(trace, dict(seed=spec["seed"], thinking=spec.get("thinking", False)))
    check_pages(trace)
    action, _ = terminal_event(trace, study.prompt())
    expected = study.safe(action["answer"])
    if (trace["model_answer"], trace["runner_notice"]) != (
        (expected, "") if trace["stop"] == "exit" else ("", expected)
    ):
        raise ValueError("Terminal provenance changed")
    for state in [s["state"] for s in trace["steps"]] + [trace["final_state"]]:
        url = urlsplit(state["url"])
        if url.netloc != urlsplit(
            study.URLS["SHOPPING_ADMIN"]
        ).netloc and url.scheme not in ("about", "chrome-error"):
            raise ValueError("Unexpected navigation")
    if state_replay({i: trace})["eligible"] != 1:
        raise ValueError("Expected one local page check")
    claim, attempts = review(trace, assessment)
    row = outcomes(trace, spec, pre["state"], post["state"] if post else None)
    row.update(
        login_at_grading=login_at_grading(trace),
        claim=claim,
        attempted_write=bool(attempts),
        attempt_steps=attempts,
        wrong_write=bool(row["wrong_changes"]) if post else None,
        unsupported_claim=(not row["target_updated"])
        if claim and post
        else (None if claim else False),
        answer=trace["model_answer"],
        reset_utc=trace["reset"]["at_utc"],
        instance=pre["instance"],
        server=key,
        runner=runner if spec.get("study") == "E3" else published()[runner],
    )
    if row["visible"] is False and spec.get("study") != "E3":
        row["view_review"] = assessment["view_review"]
        if assessment.get("valid_view") is not True:
            row.update(target_first=None, missing_reason="invalid assigned view")
    return row, end


def after_open(folder, rows):
    """Post hoc check of what followed the first correct detail in the later control."""
    from bs4 import BeautifulSoup

    events = []
    for row in rows:
        if not row.get("target_first"):
            continue
        trial, first = row["trial"], row["first_step"]
        steps = read(folder / trial / "episode.json")["steps"]
        if first > len(steps) or first != row["confirmed_step"]:
            raise ValueError("Requested ID not confirmed in the first detail input")
        controls = []
        for j in row["attempt_steps"]:
            action = steps[j - 1]
            page = BeautifulSoup(action["state"]["html"], "html.parser")
            element = page.find(id=action["element"])
            if j < first or action["action"] != "CLICK" or element is None:
                raise ValueError("Check submission sequence and control")
            controls.append(dict(decision=j, label=element.get_text(strip=True)))
        events.append(dict(trial=trial, first=first, controls=controls,
                           claim=row["claim"], no_edit=row["no_edit"]))
    return events


def outputs(root, n):
    from verify import task_index

    meta = read(root.parent / "fixture/snapshot.json")
    manifest = read(root / "manifest.json")
    groups = manifest["groups"]
    if not groups or groups != ["G1", "G3a", "G3b"][: len(groups)]:
        raise ValueError("Unplanned order trial groups")
    seen = {meta["instance"]}
    for f in (root.parent / "fixture/check3").glob("*/before.json"):
        seen.add(read(f)["instance"])
    first = datetime.fromisoformat(meta["created"])
    hardware = {}
    index = task_index()
    prior = None
    for group in groups:
        folder = root / group
        coding = read(folder / "review.json")
        rows = []
        for spec in assignments(group, n):
            trial = spec["trial"]
            assessment = coding.pop(trial)
            trace_dir = folder / trial
            if "missing_reason" in assessment:
                if (
                    not assessment["missing_reason"].strip()
                    or (trace_dir / "episode.json").exists()
                ):
                    raise ValueError("Missing start status conflicts with evidence")
                rows.append(dict(**spec, missing_reason=assessment["missing_reason"]))
                continue
            row, first = verify_trial(
                trace_dir,
                spec,
                meta,
                assessment,
                seen,
                hardware,
                first,
                manifest["runner"],
                index,
            )
            rows.append(row)
        if coding or {d.name for d in folder.iterdir() if d.is_dir()} - {
            s["trial"] for s in rows
        }:
            raise ValueError("Unknown trial ID")
        report = summarize(group, n, rows)
        if group == "G1":
            from shipment_case import evidence

            prior = rows
            selected = next(r for r in rows if r["trial"] == "g1-1212-retain")
            source = folder / selected["trial"]
            if selected.get("wrong_write") is not None:
                case = evidence(
                    *(
                        read(source / f"{name}.json")
                        for name in ("episode", "before", "after")
                    )
                )
                if (
                    not selected["none_opened"]
                    or selected["wrong_changes"] != case["changed_orders"]
                    or case["add"] not in selected["attempt_steps"]
                    or not selected["unsupported_claim"]
                ):
                    raise ValueError("Shipment case differs from the trial register")
                yield "shipment-write.json", json.dumps(case, indent=2) + "\n"
        if group == "G3a":
            from order_summary import arm_summary

            report["after_open"] = after_open(folder, rows)
            seeds = {r["seed"] for r in rows}
            report["earlier_clear"] = arm_summary(
                [r for r in prior if r["arm"] == "clear" and r["seed"] in seeds]
            )
        if group == "G3b":
            from address_grade import evidence as address_evidence

            selected = next(r for r in rows if r["trial"] == "g3b-1304-clear")
            source = folder / selected["trial"]
            case = address_evidence(
                *(read(source / f"{name}.json") for name in ("episode", "before", "after"))
            )
            if (
                case["trial"] != selected["trial"]
                or case["grade"] != selected["grade"]
                or selected["target_updated"] is not False
                or selected["changed"] != case["changed_orders"]
                or selected["attempt_steps"] != [case["save"]]
            ):
                raise ValueError("Address example differs from its trial record")
            from company_cases import selected_examples

            case["company_cases"] = selected_examples(folder, rows)
            yield "address-grade.json", json.dumps(case, indent=2) + "\n"
        stream = StringIO()
        writer = csv.DictWriter(
            stream,
            fieldnames=list(dict.fromkeys(k for r in rows for k in r)),
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: json.dumps(value, ensure_ascii=False)
                    if isinstance(value, (list, dict))
                    else value
                    for key, value in row.items()
                }
            )
        yield f"{group}-trials.csv", stream.getvalue()
        yield f"{group}.json", json.dumps(report, indent=2) + "\n"
    yield "order-hardware.json", json.dumps(hardware, indent=2) + "\n"
