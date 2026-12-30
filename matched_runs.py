"""Validate the same-device comparison and reconstruct the task-level tables."""

import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from confirmation_records import csv_text, require_timely
from fixture_evidence import read
from flip_audit import assess
from repeated_runs import judge_differences, reset_scope, verified_suite
from replication import phases, verify_resets
from source_map import published
from task_effects import cells_by_seed, estimate, record

ORDER = ("e1on42", "e1off42", "e1off43", "e1on43", "e1on44", "e1off44")
ARMS = ("off", "on")
SEEDS = (42, 43, 44)


def usage(rows):
    result = []
    for arm in ARMS:
        for seed in (*SEEDS, "All"):
            group = [
                r
                for r in rows
                if r["arm"] == arm and (seed == "All" or r["seed"] == seed)
            ]
            n = len(group)
            passes = sum(r["credit"] for r in group)
            failed = [r for r in group if not r["credit"]]
            stop = Counter(r["stop"] for r in group)
            failures = Counter(r["stop"] for r in failed)
            data = {
                "arm": arm,
                "seed": seed,
                "episodes": n,
                "passes": passes,
                "rate": passes / n,
            }
            for k in (
                "steps",
                "prompt_tokens",
                "completion_tokens",
                "reasoning_tokens",
                "wall_s",
            ):
                total = (
                    sum(r[k] for r in group) if all(r[k] != "" for r in group) else None
                )
                data[k] = total
                data[k + "_per_episode"] = total / n if total is not None else None
                data[k + "_per_pass"] = (
                    total / passes if passes and total is not None else None
                )
            for label in ("exit", "limit", "repeat", "parse", "context"):
                data["stop_" + label] = stop[label]
                data["failure_" + label] = failures[label]
            for label in ("rejected", "truncated", "execution_errors"):
                data[label + "_decisions"] = sum(r[label] for r in group)
                data[label + "_episodes"] = sum(r[label] > 0 for r in group)
                data[label + "_failures"] = sum(r[label] > 0 for r in failed)
            result.append(data)
    return result


def analysis(rows):
    by_task = defaultdict(dict)
    sites = {}
    for row in rows:
        i = row["lite_id"]
        if sites.setdefault(i, row["site"]) != row["site"]:
            raise ValueError("Starting site varies within task")
        by_task[i][row["arm"], row["seed"]] = row["credit"]
    if sorted(by_task) != list(range(165)):
        raise ValueError("Incomplete task set")
    effects = [estimate(rows, "All")]
    for site in sorted(set(sites.values())):
        effects.append(estimate([r for r in rows if r["site"] == site], site))
    tasks = []
    changes = []
    for i, site in sorted(sites.items()):
        scores = by_task[i]
        off, on = (sum(scores[a, s] for s in SEEDS) for a in ARMS)
        gains = [s for s in SEEDS if not scores["off", s] and scores["on", s]]
        losses = [s for s in SEEDS if scores["off", s] and not scores["on", s]]
        tasks.append(
            {
                "lite_id": i,
                "site": site,
                "off": off,
                "on": on,
                "delta": (on - off) / len(SEEDS),
                "gain_seeds": " ".join(map(str, gains)),
                "loss_seeds": " ".join(map(str, losses)),
            }
        )
        for seed in SEEDS:
            if seed in gains or seed in losses:
                changes.append(
                    {
                        "lite_id": i,
                        "seed": seed,
                        "site": site,
                        "direction": "gain" if seed in gains else "loss",
                    }
                )
    return {
        "episodes": rows,
        "effects": effects,
        "tasks": tasks,
        "changes": changes,
        "seeds": list(cells_by_seed(rows)),
        "usage": usage(rows),
    }


def grading_groups(tasks, index):
    """Post hoc breakdown. URL-only tasks are a subset of local checks."""
    families = {"rules": "rules", "answer": "semantic", "page": "semantic"}
    groups = {"rules": [], "semantic": [], "url_only": []}
    for task in tasks:
        spec = index[task["lite_id"]]
        family = families[spec["group"]]
        groups[family].append(task)
        if spec["evaluator"] == "url_match":
            if family != "rules":
                raise ValueError("Unexpected judge on a URL-only task")
            groups["url_only"].append(task)
    for name, subset in groups.items():
        yield dict(
            group=name, tasks=len(subset), episodes_per_mode=len(subset) * len(SEEDS),
            off_passes=sum(t["off"] for t in subset),
            on_passes=sum(t["on"] for t in subset),
        )


def audit_counts(changes, reviews):
    """Include both members of each discordant pair, even where readers disagree."""
    expected = Counter(
        (r["lite_id"], r["seed"], r["direction"], arm, int(arm == credited))
        for r in changes
        for credited in ["on" if r["direction"] == "gain" else "off"]
        for arm in ARMS
    )
    observed = Counter(
        (r["lite_id"], r["seed"], r["direction"], r["arm"], r["credit"])
        for r in reviews
    )
    if observed != expected:
        raise ValueError("Audit must cover both sides of every change")
    for direction in ("gain", "loss"):
        for credit in (1, 0):
            cases = [
                r for r in reviews
                if r["direction"] == direction and r["credit"] == credit
            ]
            labels = Counter(r["settled"] for r in cases)
            yield dict(
                direction=direction,
                credit=credit,
                episodes=len(cases),
                tasks=len({r["lite_id"] for r in cases}),
                both_supported=sum(r["both_supported"] for r in cases),
                disagreements=sum(r["first"] != r["second"] for r in cases),
                settled_supported=labels["supported"],
                settled_contradicted=labels["contradicted"],
                settled_indeterminate=labels["indeterminate"],
            )


def verify_launch(folder, store, episodes):
    """Check the boundary of a browser launch failure before a first observation."""
    lines = (folder / "attempt.jsonl").read_text().splitlines()
    if len(lines) != 1:
        raise ValueError("Expected a header without a served decision")
    header = json.loads(lines[0])
    after = read(folder / "resumed.json")
    boundary = read(folder / "continuity.json")
    trace = episodes[header["task_id"]]
    diagnostic = (folder / "launch.log").read_text()
    if (
        header != dict(after, start=header["start"])
        or header["condition"] != store["run"]
        or header["server"] != trace["server_sha256"]
        or not all(s in diagnostic for s in ("BrowserType.launch", "signal=SIGSEGV"))
        or not datetime.fromisoformat(store["ready_utc"])
        < datetime.fromisoformat(header["start"])
        < datetime.fromisoformat(boundary["at"])
        < datetime.fromisoformat(after["start"])
        < datetime.fromisoformat(trace["reset"]["at_utc"])
    ):
        raise ValueError("Browser launch or restart changed")
    expected = [
        [s["instance"], s["image"], s["started"], "running", "0", "0", "false"]
        for s in store["services"]
    ]
    if expected != [row.split() for row in boundary["services"]]:
        raise ValueError("Site continuity lost during browser relaunch")
    for task in boundary["completed"]:
        e = episodes[task]
        if (
            e["server_sha256"] != header["server"]
            or datetime.fromisoformat(e["reset"]["at_utc"])
            >= datetime.fromisoformat(boundary["at"])
        ):
            raise ValueError("Earlier episode did not precede relaunch")
    return dict(
        run=header["condition"], lite_id=header["task_id"], stage="browser launch",
        decisions_before_interruption=len(lines) - 1,
        preserved_tasks=" ".join(map(str, boundary["completed"])),
    )


def comment_row(case, arm, seed, requested):
    """Contrast immediate evidence after posting with the two final page checks."""
    thread = case["required_path"].rstrip("/")
    prefix = thread + "/comment/"
    observed, nested = [], []
    for step in case["decisions"]:
        post = step.get("post")
        if (post and post["observed_comment_id"] is not None
                and post["draft"] == requested and post["next_path"].startswith(prefix)):
            observed.append(str(step["decision"]))
            if post["reply_to_comment"]:
                nested.append(str(step["decision"]))
    final = case["final_path"].rstrip("/")
    return dict(
        lite_id=case["task_id"], arm=arm, seed=seed,
        post_clicks=case["post_clicks"], seen_after=" ".join(observed),
        nested_after=" ".join(nested),
        on_thread=int(final == thread or final.startswith(prefix)),
        body_match=int(case["graded_value"] == [requested]), credit=case["score"],
    )


def submission_comments(case, arm, seed):
    """Post hoc check for comments during tasks graded on a submission."""
    import re

    strict, partial = [], []
    for step in case["decisions"]:
        post = step.get("post")
        if not post or step["execution_error"]:
            continue
        if post["observed_comment_id"] is not None:
            strict.append(str(step["decision"]))
        elif (post["matches_non_form_body"]
              and re.search(r"/comment/\d+/?$", post["next_path"])
              and post["next_path"].rstrip("/") != step["path"].rstrip("/")):
            partial.append(str(step["decision"]))
    return dict(
        lite_id=case["task_id"], arm=arm, seed=seed, credit=case["score"],
        confirmed_after=" ".join(strict), body_and_url_only_after=" ".join(partial),
    )


def box_clicks(group, arm, seed):
    """Find accepted clicks naming a visible box rather than an HTML identifier."""
    from bs4 import BeautifulSoup

    for i, episode in sorted(group.items()):
        for n, step in enumerate(episode["steps"], 1):
            argument = step["element"]
            if step["action"] != "CLICK" or step["parse_error"] or not argument:
                continue
            if "," not in argument:
                continue
            page = BeautifulSoup(step["state"]["html"], "html.parser")
            boxes = page.find_all(attrs={"data-bbox": argument})
            if not boxes or page.find(id=argument) is not None:
                continue
            row = None
            if len(boxes) == 1:
                box = boxes[0]
                row = box if box.name == "tr" else box.find_parent("tr")
            yield dict(
                lite_id=i, arm=arm, seed=seed, decision=n,
                box_matches=len(boxes),
                ids_in_row=(
                    len(row.find_all(id=True)) + int(row.has_attr("id"))
                    if row is not None else ""
                ),
                execution_error=int(bool(step["execution_error"])),
            )


def outputs(root):
    from verify import table, task_index
    from url_history import observations, summary
    from draft_history import drafts, refund_inputs
    from address_history import address_row
    from forum_state import forum_case
    from reference_notes import notes
    from repetition import click_spacing, repeated_views, repeated_typing
    from option_values import value_only
    from study import URLS, tasks

    manifest = read(root / "manifest.json")
    if manifest["completed"] != list(ORDER) or manifest["runner"] not in published():
        raise ValueError("Run order or runner differs from the protocol")
    if read(Path(__file__).with_name("suite-order.json")) != [
        [b, q] for b, q in phases()
    ]:
        raise ValueError("Changed task order")
    receipts = [
        read(root / name / f"{block}.json")
        for name in ORDER
        for block in ("store", "map")
    ]
    ready = verify_resets(receipts)
    index = task_index()
    rows = []
    hardware = {}
    coverage = {}
    prior = None
    audit = root / "audit"
    reviews = []
    pair = {}
    url_rows = []
    draft_rows = []
    refund_rows = []
    address_rows = []
    comment_rows = []
    submission_rows = []
    box_rows = []
    reference_rows = []
    repeats = []
    typing = []
    options = []
    spacing = []
    yield "e1-resets.csv", reset_scope(receipts)
    for name in ORDER:
        condition = {"seed": int(name[-2:]), "thinking": name.startswith("e1on")}
        group, prior = verified_suite(
            root, name, condition, ready, manifest["runner"], hardware, prior,
            coverage=coverage,
        )
        if name == ORDER[0]:
            from task_boundary import verify_boundary

            event = verify_launch(root / "launch" / name, receipts[0], group)
            yield "e1-interruption.csv", csv_text([event])
            yield "e1-resumption.csv", csv_text(
                verify_boundary(root / "boundary" / name, receipts[0], group)
            )
        mode = "on" if condition["thinking"] else "off"
        url_rows.extend(observations(group, mode, condition["seed"]))
        box_rows.extend(box_clicks(group, mode, condition["seed"]))
        draft_rows.extend(drafts(group, mode, condition["seed"]))
        refund_rows.extend(refund_inputs(group[123], mode, condition["seed"], tasks[123]))
        address_rows.append(address_row(group[125], mode, condition["seed"], tasks[125]))
        (rule,) = tasks[141]["eval"]["program_html"]
        comment_rows.append(comment_row(forum_case(group[141]), mode, condition["seed"],
                                        rule["required_contents"]["exact_match"]))
        reference_rows.extend(notes(group, mode, condition["seed"], tasks, URLS))
        repeats.extend(repeated_views(group, mode, condition["seed"]))
        typing.extend(repeated_typing(group, mode, condition["seed"]))
        options.extend(value_only(group, mode, condition["seed"]))
        spacing.extend(click_spacing(group, mode, condition["seed"]))
        sites, judges = table(group)
        yield name + "-sites.csv", sites
        yield name + "-judges.json", judges
        yield (
            name + "-differences.csv",
            judge_differences(
                group,
                read(root / name / "split-review.json"),
                json.loads(judges)["binary_disagreement_ids"],
            ),
        )
        rows.extend(record(e, index[i]["start_site"]) for i, e in sorted(group.items()))
        if audit.is_dir():
            for i, episode in sorted(group.items()):
                rules = tasks[i]["eval"].get("program_html") or []
                if rules and ".submission__inner" in rules[0]["locator"]:
                    submission_rows.append(
                        submission_comments(forum_case(episode), mode, condition["seed"])
                    )
            pair["on" if condition["thinking"] else "off"] = group
            if len(pair) == 2:
                reviews.extend(
                    assess(pair["off"], pair["on"], audit / str(condition["seed"]))
                )
                pair.clear()
    require_timely(prior)
    if (
        len(hardware) != 1
        or next(iter(hardware.values()))["device"] != "NVIDIA A100-SXM4-40GB"
    ):
        raise ValueError("The matched contrast requires one A100 serving session")
    yield "e1-replay.json", json.dumps(coverage, indent=2) + "\n"
    tables = analysis(rows)
    tables["grading"] = list(grading_groups(tables["tasks"], index))
    tables["drafts"] = draft_rows
    tables["refund-inputs"] = refund_rows
    tables["address"] = address_rows
    tables["comments"] = comment_rows
    if box_rows:
        tables["box-clicks"] = box_rows
    tables["reference-notes"] = reference_rows
    tables["repetition"] = repeats
    if typing:
        tables["type-repeats"] = typing
    if options:
        tables["option-values"] = options
    if spacing:
        tables["click-spacing"] = spacing
    tables["url-history"] = url_rows
    tables["url-summary"] = list(summary(url_rows))
    if audit.is_dir():
        tables["submission-comments"] = submission_rows
        tables["audit-counts"] = list(audit_counts(tables["changes"], reviews))
        if reviews:
            tables["audit"] = reviews
    for key, records in tables.items():
        if key == "changes" and not records:
            yield "e1-changes.csv", "lite_id,seed,site,direction\n"
        else:
            yield f"e1-{key}.csv", csv_text(records)
