"""Rebuild the registered repair comparison from the selected suites."""

from datetime import datetime, timedelta
import json
from pathlib import Path

from confirmation_records import CUTOFF, csv_text, require_timely
from fixture_evidence import read
from matched_runs import ORDER
from repair_design import assignments, conditions, layout
from repair_effects import episode, compare, mechanisms, path_credits
from repair_replay import replay_outputs
from repeated_runs import judge_differences, reset_scope, server, verified_suite
from replication import phases, verify_resets
from source_map import git, published

def check_design(root, design, runner):
    registration = published()[runner]
    names = ["contract.patch", "repair.py", "e2.md", "repair_design.py", "exit_cohort.py"]
    if design == "cohort":
        names.append("exit-cohort.csv")
    for name in names:
        if git("show", f"{registration}:{name}") != (root / name).read_bytes():
            raise ValueError(f"Registered input changed: {name}")
    return (root / "e2.md").read_text()


def check_lanes(labels, order, can_share):
    expected = {str(i): "alone" for _, lanes in order for seq in lanes.values() for i in seq}
    if "shared" in labels.values():
        site, lanes = order[0]
        if not can_share or site != "store" or len(lanes) > 2:
            raise ValueError("Unexpected shared block")
        expected.update({str(i): "shared" for seq in lanes.values() for i in seq})
    if labels != expected:
        raise ValueError("Missing or inconsistent episode lane")
    return "shared" in labels.values()


def check_devices(design, control, hardware):
    if not hardware or len({r["device"] for r in hardware.values()}) != 1:
        raise ValueError("Expected one device model for the repair experiment")
    if design == "full":
        if {r["device"] for r in hardware.values()} != {control}:
            raise ValueError("Device model differs from the matched baseline")
    elif design != "cohort" or len(hardware) != 1:
        raise ValueError("The selected pairs require one serving session")


def end_time(group):
    return max(
        datetime.fromisoformat(e["reset"]["at_utc"])
        + timedelta(seconds=e["wall_s"] - e["reset_s"])
        for e in group.values()
    )


def path_difference(a, b):
    """Post hoc, compare only messages, parser input and recorded parser output."""
    for matched, (x, y) in enumerate(zip(a, b)):
        if x["messages_sha256"] != y["messages_sha256"]:
            return matched, "messages"
        if (x["raw"]["content"] or "") != (y["raw"]["content"] or ""):
            return matched, "reply"
        if any(x[k] != y[k] for k in ("command", "action", "element", "parse_error")):
            return matched, "parse"
    return min(len(a), len(b)), "length" if len(a) != len(b) else "none"


def path_row(i, seed, a, b):
    common_steps, difference = path_difference(a, b)
    return dict(lite_id=i, seed=seed, matched_decisions=common_steps,
                first_difference=difference)


def outputs(results):
    from verify import task_index, read_run, sensitivity

    matched = results / "matched"
    root = results / "repair"
    manifest = read(root / "manifest.json")
    design = manifest["design"]
    spec = conditions(design)
    runner = manifest["runner"]
    reference = read(matched / "manifest.json")["runner"]
    if manifest["completed"] != list(spec) or runner == reference:
        raise ValueError("Unregistered repair assignment")
    protocol = check_design(Path(__file__).resolve().parent, design, runner)
    can_share = design == "cohort" and "one intact pair" in protocol
    ids = yield from replay_outputs(results, design)
    order = layout(phases(), ids)
    stacks = list(dict.fromkeys(block for block, _ in order))
    receipts = [read(root / name / f"{block}.json") for name in spec for block in stacks]
    previous = [read(matched / name / f"{block}.json")
                for name in ORDER for block in ("store", "map")]
    ready = verify_resets(previous + receipts)
    yield "e2-resets.csv", reset_scope(receipts)
    last = read_run(matched / ORDER[-1], range(165), dict(seed=44, thinking=False))
    prior = end_time(last)
    devices = {server(matched, key)["device"]
               for key in {e["server_sha256"] for e in last.values()}}
    if len(devices) != 1:
        raise ValueError("Inconsistent reference hardware")
    hardware, coverage, rows = {}, {}, []
    pending, paths = {}, []
    index = task_index()
    for name, arm, seed in assignments(design):
        if name in spec:
            lanes = read(root / name / "lanes.json")
            can_share = check_lanes(lanes, order, can_share)
            group, prior = verified_suite(
                root, name, spec[name], ready,
                runner if arm == "repaired" else reference,
                hardware, prior, ids=ids, coverage=coverage,
            )
            info = sensitivity(list(group.values()))
            yield name + "-judges.json", json.dumps(info, indent=2) + "\n"
            yield name + "-differences.csv", judge_differences(
                group, read(root / name / "split-review.json"),
                info["binary_disagreement_ids"],
            )
        else:
            # The full comparison reuses only the verified thinking runs.
            if design != "full" or arm != "shipped" or name not in ORDER:
                raise ValueError("Unknown control")
            group = read_run(matched / name, ids, dict(seed=seed, thinking=True))
            lanes = {str(i): "alone" for i in ids}
        for i, e in sorted(group.items()):
            row = episode(e, index[i]["start_site"], arm)
            rows.append(dict(run=name, lane=lanes[str(i)], **row))
            key = i, seed
            if key not in pending:
                pending[key] = e["steps"]
            else:
                paths.append(path_row(i, seed, pending.pop(key), e["steps"]))
    check_devices(design, devices.pop(), hardware)
    if any(f"The accelerator for this study is an {info['device']}." not in protocol
           for info in hardware.values()):
        raise ValueError("Hardware differs from the registered device")
    require_timely(prior)
    effects, tasks, primary = compare(rows, design, ids)
    if pending or len(paths) * 2 != len(rows):
        raise ValueError("Missing paired decision history")
    yield "e2-paths.csv", csv_text(paths)
    yield "e2-path-credits.csv", csv_text(list(path_credits(rows, paths)))
    yield "e2-replay-coverage.json", json.dumps(coverage, indent=2) + "\n"
    for label, table in (
        ("episodes", rows), ("mechanisms", list(mechanisms(rows))),
        ("effects", effects), ("tasks", tasks), ("primary", [primary]),
    ):
        yield f"e2-{label}.csv", csv_text(table)
