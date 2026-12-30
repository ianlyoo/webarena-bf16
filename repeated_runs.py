"""Reconstruct full-suite execution and grade summaries from admitted runs."""

import csv
from datetime import datetime
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from urllib.parse import urlsplit

from source_map import published
from replication import conditions, schedule, verify_resets, check_order, phases
from contrasts import contrast
from stability import stability, grid, judge_stability
from server_record import validate, MODEL, REVISION


def server(root, key):
    path = root / "servers" / (key + ".json")
    data = path.read_bytes()
    if sha256(data).hexdigest() != key:
        raise ValueError("Server receipt changed")
    receipt = json.loads(data)
    facts = validate(receipt)
    text = path.with_suffix(".txt").read_text()
    if not all(
        s in text
        for s in [
            facts["driver"],
            facts["device"],
            MODEL,
            REVISION,
            "[w=bfloat16]",
            "[kv_cache=bfloat16]",
            "Model loading took",
        ]
    ):
        raise ValueError("Missing device, revision or precision evidence")
    (launcher,) = [
        json.loads(line)
        for line in text.splitlines()
        if line.startswith('{"started_utc"')
    ]
    if launcher != receipt["launcher"]:
        raise ValueError("Server log disagrees with launch receipt")
    return facts


def costs(group):
    steps = [s for e in group.values() for s in e["steps"]]
    return dict(
        decisions=len(steps) / len(group),
        prompt_tokens=sum(s["usage"]["prompt_tokens"] for s in steps) / len(group),
        generated_tokens=sum(s["usage"]["completion_tokens"] for s in steps)
        / len(group),
    )


def scores(group):
    return {i: e["score"] for i, e in group.items()}


def compare(base, arm, blocks):
    paired = contrast(list(map(scores, base)), list(map(scores, arm)), blocks)
    for a, b, row in zip(base, arm, paired["by_seed"]):
        matched = []
        for i in a:
            if any(
                a[i][k] != b[i][k]
                for k in ("intent", "start_url", "sites", "group", "old_task_id")
            ):
                raise ValueError(f"Condition differs on task {i}")
            if (
                a[i]["reset"]["initial_html_sha256"]
                == b[i]["reset"]["initial_html_sha256"]
            ):
                matched.append(i)
        row["seed"] = a[0]["settings"]["seed"]
        if row["seed"] != b[0]["settings"]["seed"]:
            raise ValueError("Misaligned seeds")
        row["initial_html_equal"] = dict(
            ids=matched,
            gained=sorted(set(row["gained"]) & set(matched)),
            lost=sorted(set(row["lost"]) & set(matched)),
        )
        left, right = costs(a), costs(b)
        row["costs"] = dict(
            base=left, variant=right, delta={k: right[k] - left[k] for k in left}
        )
    return paired


def judge_differences(group, notes, ids):
    from bs4 import BeautifulSoup
    from verify import labels

    if set(notes) != set(map(str, ids)):
        raise ValueError("Expected a review for every binary disagreement")
    stream = StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "lite_id",
            "primary_1",
            "primary_2",
            "primary_3",
            "secondary",
            "rule_factor",
            "grade",
            "decision",
            "field",
            "excerpt",
            "review",
        ]
    )
    for i in sorted(ids):
        e = group[i]
        note = notes[str(i)]
        n = note["decision"]
        if not 1 <= n <= len(e["steps"]):
            raise ValueError("Invalid review step")
        step = e["steps"][n - 1]
        html = BeautifulSoup(step["state"]["html"], "html.parser")
        field = note["field"]
        value = {
            "visible_text": " ".join(" ".join(html.stripped_strings).split()),
            "url": step["state"]["url"],
            "command": step["command"],
            "runner_notice": e["runner_notice"],
            "model_answer": e["model_answer"],
        }[field]
        if field in ("runner_notice", "model_answer") and n != len(e["steps"]):
            raise ValueError("Terminal answer cited before the last decision")
        if (
            not note["excerpt"].strip()
            or note["excerpt"] not in value
            or not note["review"].strip()
        ):
            raise ValueError("Missing evidence for judge disagreement")
        votes, alternate = labels(e)
        writer.writerow(
            [
                i,
                *votes,
                alternate,
                e["rule_factor"],
                e["score"],
                n,
                field,
                note["excerpt"],
                note["review"],
            ]
        )
    return stream.getvalue()


def identities(services):
    """Docker can reorder the same mount records between inspections."""
    return {
        item["service"]: (
            item["instance"],
            item["image"],
            sorted(item["mounts"], key=lambda mount: mount["target"]),
        )
        for item in services
    }


def reset_scope(receipts):
    """Summarize container and mounted storage identities at first use only."""
    groups = {}
    for record in receipts:
        prefix = f"lite-{record['run']}-"
        for service in record["services"]:
            name = service["service"]
            key = record["block"], name.removeprefix(prefix)
            groups.setdefault(key, []).append(service)
    buf = StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "block",
            "service",
            "starts",
            "distinct_instances",
            "writable_mounts",
            "distinct_writable_sources",
        ]
    )
    for key, items in sorted(groups.items()):
        sources = [
            m["source_sha256"] for s in items for m in s["mounts"] if m["writable"]
        ]
        writer.writerow(
            [
                *key,
                len(items),
                len({s["instance"] for s in items}),
                len(sources),
                len(set(sources)),
            ]
        )
    return buf.getvalue()


def check_answers(episodes):
    """Parse each action and reproduce the exact answer supplied to the scorer."""
    from answer_replay import terminal_event
    import study

    template = study.prompt()
    for e in episodes:
        action, _ = terminal_event(e, template)
        answer = study.safe(action["answer"])
        if (e["model_answer"], e["runner_notice"]) != (
            (answer, "") if e["stop"] == "exit" else ("", answer)
        ):
            raise ValueError("Wrong answer provenance")


def check_rubrics(group):
    from answer_replay import answer_replay, semantic_answers, state_replay
    from verify import replay_coverage

    return replay_coverage(
        group, state_replay(group), answer_replay(group), semantic_answers(group)
    )


def verified_suite(
    root, name, condition, ready, runner, hardware, prior=None, *, ids=None, coverage=None
):
    """Reconcile the scorer, reset lifecycle, request order and session for one suite."""
    from release_pages import check_pages
    from study import URLS
    from verify import read_run

    order = phases()
    if ids is None:
        ids = range(165)
    else:
        from repair_design import layout

        order = layout(order, ids)
    group = read_run(root / name, ids, condition)
    end, last = prior, None
    counts = {}
    for block, queues in order:
        start = end
        if block != last:
            k = counts.get(block, 0)
            start = ready[name, block]
            if k:
                record = json.loads(
                    (root / name / f"{block}-resume-{k}.json").read_text()
                )
                start = verify_resets([record])[name, block]
                initial = json.loads((root / name / f"{block}.json").read_text())

                if identities(record["services"]) != identities(
                    initial["services"]
                ):
                    raise ValueError("Replaced site during joint tasks")
            if end is not None and start < end:
                raise ValueError("Site transition before previous phase finished")
            counts[block] = k + 1
        end = check_order(group, queues, start)
        last = block
    for i, e in group.items():
        key = e["server_sha256"]
        if key not in hardware:
            hardware[key] = server(root, key)
        if (
            e["navigation_policy"] != "task_scope"
            or e["runner_commit"] != runner
            or datetime.fromisoformat(hardware[key]["started_utc"])
            >= datetime.fromisoformat(e["reset"]["at_utc"])
        ):
            raise ValueError(f"Provenance mismatch for {name} task {i}")
        e["accelerator"] = hardware[key]["device"]
        origins = {urlsplit(URLS[s.upper()]).netloc for s in e["sites"]}
        for state in [s["state"] for s in e["steps"]] + [e["final_state"]]:
            url = urlsplit(state["url"])
            if url.netloc not in origins and url.scheme not in {
                "about",
                "chrome-error",
            }:
                raise ValueError(f"Outside visit on {name} task {i}")
        check_pages(e)
    if condition.get("repaired"):
        from repair import check_repaired

        report = check_repaired(group.values())
    else:
        check_answers(group.values())
        if coverage is not None:
            report = check_rubrics(group)
    if coverage is not None:
        if report["unique"] != len(group):
            raise ValueError("Incomplete rubric coverage")
        coverage[name] = report
    return group, end


def outputs(root, discovery=None):
    from address_case import evidence as address_evidence
    from order_views import exposure
    from answer_replay import answer_replay, semantic_answers, state_replay, word_boundaries
    from browser_scope import navigation_report
    from study import URLS
    from verify import table, replay_coverage

    specification = conditions()
    manifest = json.loads((root / "manifest.json").read_text())
    runs = manifest["completed"]
    if not runs or list(specification)[: len(runs)] != runs:
        raise ValueError("Expected the prespecified run sequence")
    blocks = schedule()
    assignment = {
        i: block
        for block, queues in blocks.items()
        for ids in queues.values()
        for i in ids
    }
    receipts = [
        json.loads((root / name / (block + ".json")).read_text())
        for name in runs
        for block in blocks
    ]
    ready = verify_resets(receipts)
    yield "reset-scope.csv", reset_scope(receipts)
    if json.loads(Path(__file__).with_name("suite-order.json").read_text()) != [
        [k, q] for k, q in phases()
    ]:
        raise ValueError("Changed suite order")
    if len(set(manifest["runners"].values())) != 1:
        raise ValueError("Mixed runner revisions")
    hardware, groups, summary, rows = {}, {}, {}, []
    judge_reports = {}
    boundaries = {}
    for name in runs:
        group, _ = verified_suite(root, name, specification[name], ready,
                                  manifest["runners"][name], hardware)
        for i, e in group.items():
            key = e["server_sha256"]
            rows.append(
                dict(
                    run=name,
                    task=i,
                    record=f"replication/{name}/{i:03}.json",
                    block=assignment[i],
                    reset_utc=e["reset"]["at_utc"],
                    initial_html=e["reset"]["initial_html_sha256"],
                    initial_messages=e["steps"][0]["messages_sha256"],
                    score=e["score"],
                    stop=e["stop"],
                    **costs({i: e}),
                    runner=published()[e["runner_commit"]],
                    server=key,
                )
            )
        answers = answer_replay(group)
        boundaries[name] = word_boundaries(answers["tasks"])
        summary[name] = dict(
            costs=costs(group),
            coverage=replay_coverage(
                group,
                state_replay(group),
                answers,
                semantic_answers(group),
            ),
        )
        sites, judges = table(group)
        judge_report = json.loads(judges)
        if name.startswith("suite"):
            judge_reports[group[0]["settings"]["seed"]] = judge_report
        navigation = navigation_report(group, URLS.values())
        yield name + "-navigation.json", json.dumps(navigation, indent=2) + "\n"
        yield name + "-sites.csv", sites
        yield name + "-judges.json", judges
        yield (
            name + "-differences.csv",
            judge_differences(
                group,
                json.loads((root / name / "split-review.json").read_bytes()),
                judge_report["binary_disagreement_ids"],
            ),
        )
        yield name + "-views.json", json.dumps(exposure(group), indent=2) + "\n"
        if name == "thinking42":
            from interruption import excluded_attempt

            folder = root / name
            journal = json.loads((folder / "interruption.json").read_bytes())
            reset = json.loads((folder / "store.json").read_bytes())
            attempt = excluded_attempt(
                journal, reset, manifest["runners"][name], {e["server_sha256"] for e in group.values()}
            )
            yield "thinking42-exclusion.json", json.dumps(attempt, indent=2) + "\n"
        if name == "suite42":
            if discovery is not None:
                from stability import discovery_overlap

                overlap = discovery_overlap(discovery, group)
                yield "discovery-overlap.json", json.dumps(overlap, indent=2) + "\n"
            yield (
                "address-write.json",
                json.dumps(address_evidence(group, root / name), indent=2) + "\n",
            )
        if name == "suite43":
            from wishlist_case import evidence as wishlist_evidence

            yield (
                "wishlist-exposure.json",
                json.dumps(wishlist_evidence(group, root / name), indent=2) + "\n",
            )
        if name == "suite44":
            from cancellation_case import evidence as cancellation_evidence
            from readiness import evidence as readiness_evidence

            yield (
                "readiness.json",
                json.dumps(readiness_evidence(group, root / name), indent=2) + "\n",
            )
            yield (
                "cancellation.json",
                json.dumps(cancellation_evidence(group, root / name), indent=2) + "\n",
            )
        groups[name] = group
    if discovery is not None:
        boundaries["primary"] = word_boundaries(answer_replay(discovery)["tasks"])
    yield "word-boundaries.json", json.dumps(boundaries, indent=2) + "\n"
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    yield "replication.csv", buf.getvalue()
    out = dict(runs=summary, hardware=hardware)
    baseline = [groups[k] for k in runs if k.startswith("suite")]
    by_seed = {group[0]["settings"]["seed"]: group for group in baseline}
    report, by_task, marks = stability(by_seed)
    report["judge_check"] = judge_stability(by_seed, judge_reports)
    yield "stability.csv", by_task
    yield "stability.json", json.dumps(report, indent=2) + "\n"
    if len(baseline) == 3:
        out["baseline"] = report["baseline"]
        yield "stability.svg", grid(report, marks)
    if discovery is not None and "suite43" in groups:
        from order_history import record as sequence_record

        history = {"primary": sequence_record(discovery)}
        for run, episodes in groups.items():
            if run.startswith("suite"):
                history[run] = sequence_record(episodes)
        yield "order-history.json", json.dumps(history, indent=2) + "\n"
    yield "replication.json", json.dumps(out, indent=2) + "\n"
