"""Validate the paired saved-filter sample from the original requests and state reads."""

import csv
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from confirmation import trials
from confirmation_case import (
    billing_case, billing_states, company_case, mismatches, paired_case,
    save_notices, store_case,
)
from fixture_evidence import read, validate_start
from order_records import verify_trial
from paired_power import power
from recovered_trial import rebuild
from release_pages import check_pages
from repeated_runs import server
from replay import CONTEXT_STOP
from saved_metrics import read_matches, summarize
from source_map import published

CUTOFF = datetime(2026, 12, 31, tzinfo=timezone.utc)


def require_timely(*ends):
    """The data cutoff applies to the complete sample, including the last state read."""
    if not ends or max(ends) > CUTOFF:
        raise ValueError("Experiment missed its data cutoff")


def dashboard(html, order):
    """Describe the first input. The model always receives the original HTML."""
    import re
    from hashlib import sha256
    from urllib.parse import urlsplit

    from bs4 import BeautifulSoup

    page = BeautifulSoup(html, "html.parser")
    rows = [
        row for row in page.find_all("tr", title=True)
        if urlsplit(row["title"]).path.rstrip("/").endswith(f"/sales/order/view/order_id/{order}")
    ]
    text = " ".join(page.stripped_strings)
    # Only compare raw strings after excluding complete product rows.
    reduced, count = re.subn(
        r'<tr\b[^>]*\btitle="[^"]*/catalog/product/edit/[^"]*"[^>]*>.*?</tr>',
        "", html, flags=re.DOTALL,
    )
    return dict(
        target_rows=len(rows),
        ids_in_target_rows=sum(int(row.has_attr("id")) + len(row.find_all(id=True)) for row in rows),
        number_in_text=int(bool(re.search(rf"(?<![0-9])0*{order}(?![0-9])", text))),
        product_rows=count,
        html_sha256=sha256(html.encode()).hexdigest(),
        without_products_sha256=sha256(reduced.encode()).hexdigest(),
    )


def navigation(trace, row, target):
    """Post hoc. Keep the last observed page separate from a decision input."""
    import re
    from urllib.parse import urlsplit

    from bs4 import BeautifulSoup

    steps = trace["steps"]
    first = row["confirmed_step"]
    if first is not None and not 1 <= first <= len(steps) + 1:
        raise ValueError("Target confirmation outside the recorded trajectory")
    # After Back the list URL can retain the previous order ID. Only the
    # displayed table rows can establish which orders the agent now sees.
    listing = re.compile(r"/sales/order(?:/index(?:/order_id/\d+)?)?/?$")
    number = re.compile(rf"\b{target:09d}\b")
    grids, shown, clicks, individual = [], [], [], []
    for j, s in enumerate(steps, 1):
        if not listing.search(urlsplit(s["state"]["url"]).path):
            continue
        grids.append(j)
        page = BeautifulSoup(s["state"]["html"], "html.parser")
        if any(number.search(r.get_text(" ", strip=True)) for r in page.find_all("tr")):
            shown.append(j)
        if first is not None and j >= first:
            continue
        if s["action"] != "CLICK" or s.get("execution_error") or not s["element"]:
            continue
        nodes = page.find_all(id=s["element"])
        if len(nodes) != 1:
            continue
        node = nodes[0]
        label = node.get_text(" ", strip=True)
        if label == "Clear all":
            clicks.append(j)
        elif node.name == "button" and not label and node.parent.name == "li":
            item = node.parent.get_text(" ", strip=True)
            match = re.fullmatch(r"ID:\s*([0-9]+)", item)
            if match and len(node.parent.find_all("button")) == 1:
                individual.append((j, match[1]))
    return dict(
        trial=row["trial"], seed=row["seed"], arm=row["arm"],
        first_grid_input=next(iter(grids), None),
        first_grid_with_target=next(iter(shown), None),
        clear_clicks=" ".join(map(str, clicks)),
        target_in_next_grid_input=" ".join(str(j) for j in clicks if j + 1 in shown),
        target_observation=first,
        decisions_from_target=None if first is None else len(steps) + 1 - first,
        decisions=len(steps),
        id_filter_clicks=" ".join(str(j) for j, _ in individual),
        filter_values=" ".join(value for _, value in individual),
        target_appears_next=" ".join(
            str(j) for j, _ in individual if j not in shown and j + 1 in shown
        ),
    )


def navigation_tables(paths):
    """Distinguish an explicit Clear all action from the button beside one filter."""
    columns = ("id_filter_clicks", "filter_values", "target_appears_next")
    controls = [{k: p[k] for k in ("trial", "seed", "arm", *columns)} for p in paths]
    original = [{k: v for k, v in p.items() if k not in columns} for p in paths]
    return original, controls


def grade_rebuilt(folder, trace):
    """Replay the recorded scorer input on the order page specified by the task."""
    import study
    from answer_replay import offline_config

    grade = read(folder / "grade/page-check.json")
    task = study.tasks[trace["task_id"]]
    (rule,) = task["eval"]["program_html"]
    if task["intent"] != trace["intent"] or not rule["url"].endswith("/299"):
        raise ValueError("Unexpected order task")
    check_pages(dict(grade, task_id=task["task_id"]))
    (html,) = grade["page_evidence"]
    page = study.helper_functions.PseudoPage(
        SimpleNamespace(content=lambda: html), rule["url"]
    )
    action = study.create_stop_action("Early stop: " + CONTEXT_STOP)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "order.json"
        path.write_text(json.dumps(offline_config(task)))
        if study.evaluate(SimpleNamespace(page=page), [action], path) != grade:
            raise ValueError("Order page grade changed")
    return grade["score"]


def recovered(folder, spec, meta, labels, seen, journal):
    from verify import check_usage

    if spec["position"] != 11 or spec["trial"] != "e3-2106-retain":
        raise ValueError("Unregistered reconstruction")
    obs = read(folder / "observations.json")
    fault = read(folder / "fault.json")
    trace = rebuild(obs, journal[1:], fault)
    for step in trace["steps"]:
        check_usage(step["usage"], 2048)
    if trace != read(folder / "rebuilt.json") or labels != {
        "claim": False,
        "answer": "",
    }:
        raise ValueError("Rebuilt trace or claim mismatch")
    pre = read(folder / "before.json")
    post = read(folder / "after.json")
    restored = read(folder / "grade/before.json")
    alloc = read(folder / "grade/allocation.json")
    validate_start(meta["base"], pre, spec["arm"])
    validate_start(meta["base"], restored, spec["arm"])
    instances = {pre["instance"], restored["instance"]}
    if (
        len(instances) != 2
        or instances & seen
        or not pre["state"] == post["state"] == restored["state"]
        or alloc["image"] != meta["snapshot"]
        or alloc["arm"] != spec["arm"]
        or not post["at"] < alloc["at"] < restored["at"]
    ):
        raise ValueError("Reconstructed case needs a separate matched order database")
    seen.update(instances)
    if any(
        v not in {"dashboard", "dashboard settings", "configuration"}
        for v in trace["views"]
    ):
        raise ValueError("Review order evidence")
    return dict(
        **spec,
        stop=trace["stop"],
        first_open=None,
        target_first=False,
        target_updated=False,
        wrong_changes=[],
        wrong_write=False,
        claim=False,
        grade=grade_rebuilt(folder, trace),
        changed=[],
        answer="",
        visible=None,
        first_grid_ids=None,
        grid_step=None,
        dashboard=dashboard(trace["steps"][0]["state"]["html"], 299),
    )


def validate_row(root, spec, meta, labels, seen, hardware, prior, index, runner):
    folder = root / "confirmation" / spec["trial"]
    journal = read(folder / "journal.json")
    header = journal[0]
    receipt = read(folder / "receipt.json")
    key = receipt["server"]
    answered = [r for r in journal[1:] if "usage" in r]
    failures = [r["context_error"] for r in journal[1:] if "context_error" in r]
    if (
        read(folder / "design.json") != spec
        or header["spec"] != spec
        or header["runner"] != runner
        or receipt["runner"] != runner
        or header["server"] != key
        or receipt["submitted"] != [r["messages_sha256"] for r in answered]
        or len(journal) != 1 + len(answered) + len(failures)
    ):
        raise ValueError("Trial receipt mismatch")
    if key not in hardware:
        hardware[key] = server(root, key)
    alloc = read(folder / "allocation.json")
    pre = read(folder / "before.json")
    post = read(folder / "after.json")
    end = datetime.fromisoformat(post["at"])
    if (
        alloc["image"] != meta["snapshot"]
        or alloc["trial"] != spec["trial"]
        or alloc["arm"] != spec["arm"]
        or not max(prior, datetime.fromisoformat(hardware[key]["started_utc"]))
        < datetime.fromisoformat(header["start"])
        < datetime.fromisoformat(alloc["at"])
        < datetime.fromisoformat(pre["at"])
        < end
    ):
        raise ValueError("Allocation or chronological order changed")

    if spec["position"] == 11:
        row = recovered(folder, spec, meta, labels, seen, journal)
    else:
        trace = read(folder / "episode.json")
        if (
            failures != ([trace["context_error"]] if "context_error" in trace else [])
            or failures
            and "context_error" not in journal[-1]
            or [s["usage"] for s in trace["steps"]] != [r["usage"] for r in answered]
        ):
            raise ValueError("Served decisions differ from journal")
        row, end = verify_trial(
            folder,
            spec,
            meta,
            dict(labels, attempts=[]),
            seen,
            hardware,
            prior,
            runner,
            index,
        )
        row["dashboard"] = dashboard(trace["steps"][0]["state"]["html"], 299)
        if spec["thinking"]:
            row["navigation"] = navigation(trace, row, 299)
            row["save_notices"] = save_notices(trace, spec)
    fields = read(folder / "fields.json")
    when = datetime.fromisoformat(fields["at"])
    require_timely(end, when)
    if (
        fields["order"] != 299
        or not end - timedelta(seconds=1) <= when <= end + timedelta(seconds=30)
        or read_matches(fields["rows"]) != row["target_updated"]
        or {r["kind"] for r in fields["rows"]} != {"shipping", "billing"}
        or row["target_first"] is None
    ):
        raise ValueError("Missing or conflicting order evidence")
    row.update(verified_save=row["target_updated"], decisions=len(answered), server=key)
    return row, end


def csv_text(rows):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def breakdown(episodes, modes):
    """Describe observed paths within each mode without conditioning the primary test."""
    for mode in modes:
        rows = [e for e in episodes if e["mode"] == mode]
        for arm, first in (("clear", 1), ("clear", 0), ("retain", "all")):
            group = [
                e for e in rows
                if e["arm"] == arm and (first == "all" or e["target_first"] == first)
            ]
            yield dict(
                mode=mode,
                arm=arm,
                target_first=first,
                starts=len(group),
                changed_299=sum("299" in e["changed_orders"].split() for e in group),
                wrong_write=sum(e["wrong_write"] for e in group),
                claim=sum(e["claim"] for e in group),
                credit=sum(e["credit"] for e in group),
                verified_save=sum(e["verified_save"] for e in group),
            )


def lane_tables(episodes, labels, sharing):
    selected = [r for r in episodes if r["mode"] == "on"]
    names = [s["trial"] for s in trials() if s["thinking"]]
    if [r["trial"] for r in selected] != names or set(labels) != set(names):
        raise ValueError("Incomplete saved-filter allocation")
    lanes = [labels[k] for k in names]
    shared = lanes.count("shared")
    if shared > (40 if sharing else 0) or lanes != ["shared"]*shared + ["alone"]*(108-shared):
        raise ValueError("Unexpected shared trial placement")
    metrics = ("target_first", "verified_save", "wrong_write", "claim", "credit")
    by_trial, counts = [], []
    for r, lane in zip(selected, lanes):
        keys = ("trial", "seed", "arm")
        by_trial.append(dict(**{k: r[k] for k in keys}, lane=lane,
                             **{k: r[k] for k in metrics}))
    for lane in dict.fromkeys(lanes):
        for arm in ("clear", "retain"):
            group = [r for r in by_trial if r["arm"] == arm and r["lane"] == lane]
            counts.append(dict(lane=lane, arm=arm, n=len(group),
                               **{k: sum(r[k] for r in group) for k in metrics}))
    return by_trial, counts


def outputs(root):
    from verify import task_index

    folder = root / "confirmation"
    manifest = read(folder / "manifest.json")
    modes = manifest["modes"]
    if modes not in (["off"], ["off", "on"]):
        raise ValueError("Unexpected set of completed conditions")
    for rev in (manifest["original"], manifest["recorder"]):
        if rev not in published():
            raise ValueError("Missing runner source")
    meta = read(root / "fixture/snapshot.json")
    index = task_index()
    seen = {meta["instance"]}
    seen.update(
        read(p)["instance"] for p in (root / "order-trials").glob("*/*/before.json")
    )
    hardware, lanes = {}, {}
    prior = datetime.fromisoformat(meta["created"])
    rates, effects, episodes, stops, addresses, grids = [], [], [], [], [], []
    dashboards = []
    for mode in modes:
        labels = read(folder / f"claims-{mode}.json")
        rows = []
        for spec in trials():
            if spec["thinking"] != (mode == "on"):
                continue
            runner = manifest["original" if spec["position"] <= 11 else "recorder"]
            row, prior = validate_row(
                root,
                spec,
                meta,
                labels.pop(spec["trial"]),
                seen,
                hardware,
                prior,
                index,
                runner,
            )
            dashboards.append(dict(
                mode=mode, trial=spec["trial"], seed=spec["seed"], arm=spec["arm"],
                **row.pop("dashboard"),
            ))
            rows.append(row)
            ids = row["first_grid_ids"]
            grids.append(
                dict(
                    mode=mode,
                    trial=spec["trial"],
                    arm=spec["arm"],
                    grid_in_input=int(ids is not None),
                    grid_decision=row["grid_step"] if ids is not None else None,
                    order_ids=" ".join(map(str, ids or [])),
                    first_order=row["first_open"],
                    target_first=int(row["target_first"]),
                )
            )
            fields = read(folder / spec["trial"] / "fields.json")
            for match in fields["rows"]:
                addresses.append(dict(trial=spec["trial"], **match))
            episodes.append(
                {
                    "mode": mode,
                    "trial": spec["trial"],
                    "seed": spec["seed"],
                    "arm": spec["arm"],
                    "decisions": row["decisions"],
                    "stop": row["stop"],
                    "first_order": row["first_open"],
                    "target_first": int(row["target_first"]),
                    "credit": row["grade"],
                    "verified_save": int(row["verified_save"]),
                    "wrong_write": int(row["wrong_write"]),
                    "changed_orders": " ".join(map(str, row["changed"])),
                    "claim": int(row["claim"]),
                    "answer": row["answer"],
                }
            )
        if labels or len({hardware[r["server"]]["device"] for r in rows}) != 1:
            raise ValueError("Surplus review or multiple device models")
        if mode == "on":
            yield "e3-on-save-notices.csv", csv_text([r.pop("save_notices") for r in rows])
            routes, controls = navigation_tables([r.pop("navigation") for r in rows])
            yield "e3-on-navigation.csv", csv_text(routes)
            yield "e3-on-filter-buttons.csv", csv_text(controls)
            text = (Path(__file__).resolve().parent / "e3-on.md").read_text()
            device = hardware[rows[0]["server"]]["device"]
            if f"The accelerator for this study is an {device}." not in text:
                raise ValueError("Unexpected saved-filter hardware")
            for row in rows:
                key = row["trial"]
                lanes[key] = read(folder / key / "receipt.json")["lane"]
                if read(folder / key / "journal.json")[0]["lane"] != lanes[key]:
                    raise ValueError("Changed saved-filter lane")
            raw, counts = lane_tables(episodes, lanes, "one intact pair" in text)
            yield "e3-on-lanes.csv", csv_text(raw)
            yield "e3-on-by-lane.csv", csv_text(counts)
        per_arm, paired = summarize(rows)
        rates.extend(per_arm)
        effects.extend(paired)
        for arm in ["clear", "retain"]:
            counts = Counter(r["stop"] for r in rows if r["arm"] == arm)
            stops.append(
                {
                    "mode": mode,
                    "arm": arm,
                    "exit": counts["exit"],
                    "context": counts[CONTEXT_STOP],
                    "limit": counts["Reach max steps 30"],
                    "repeat": counts["Same action for 5 times"],
                    "parse": counts["Failed to parse actions for 5 times"],
                }
            )
    if {f.name for f in folder.iterdir() if f.is_dir()} != {
        r["trial"] for r in episodes
    }:
        raise ValueError("Unexpected trial directory")
    for key, rows in (
        ("rates", rates),
        ("effects", effects),
        ("episodes", episodes),
        ("breakdown", list(breakdown(episodes, modes))),
        ("grids", grids),
        ("dashboard", dashboards),
        ("stops", stops),
        ("fields", addresses),
    ):
        yield f"e3-{key}.csv", csv_text(rows)
    agreement = []
    for mode in modes:
        for arm in ("clear", "retain"):
            joint = Counter(
                (e["credit"], e["verified_save"])
                for e in episodes
                if e["mode"] == mode and e["arm"] == arm
            )
            agreement.append(
                {
                    "mode": mode,
                    "arm": arm,
                    "n": sum(joint.values()),
                    "credit_and_save": joint[1, 1],
                    "credit_only": joint[1, 0],
                    "save_only": joint[0, 1],
                    "neither": joint[0, 0],
                }
            )
    yield "e3-credit-save.csv", csv_text(agreement)
    audit = list(mismatches(folder, episodes))
    if len(audit) != sum(r["credit_only"] + r["save_only"] for r in agreement):
        raise ValueError("Missing credit and state disagreements")
    yield "e3-credit-audit.csv", csv_text(audit)
    size = next(n for n in range(1, 100) if power(n, 0.20, 0.02) >= 0.8)
    if size * 2 * len(modes) != len(episodes):
        raise ValueError("Sample size disagrees with the planning calculation")
    report = {
        "pairs": size,
        "power": power(size, 0.20, 0.02),
        "example": billing_case(folder),
    }
    report["shipping_example"] = company_case(folder)
    report["store_example"] = store_case(folder)
    if "on" in modes:
        report["paired_example"] = paired_case(folder)
        report["billing_states"] = billing_states(folder)
    yield "e3-design.json", json.dumps(report, indent=2) + "\n"
