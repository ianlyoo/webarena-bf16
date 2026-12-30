"""Compare credit and mechanical events on the full set of registered task pairs."""

from collections import Counter
from exit_cohort import literal_exit
from repair_design import assignments
from task_effects import bootstrap, record, sign_flip

ARMS = ("shipped", "repaired")
OUTCOMES = ("credit", "any_rejection", "rejected_steps", "steps")


def episode(e, site, arm):
    row = record(e, site)
    if row["arm"] != "on" or arm not in ARMS:
        raise ValueError("Repair study requires native thinking")
    if e["settings"]["max_tokens"] != (None if arm == "repaired" else 2048):
        raise ValueError("Wrong repair allocation")
    steps = e["steps"]
    lost = sum(bool(s["parse_error"]) or s["finish"] == "length" for s in steps)
    fixes = sum(
        s["action"] == "STOP" and not s["parse_error"] and literal_exit(s["command"]) is not None
        for s in steps
    )
    if arm == "shipped" and fixes:
        raise ValueError("Unexpected acceptance of an incomplete exit")
    return dict(
        row,
        arm=arm,
        any_rejection=int(row["rejected"] > 0),
        rejected_steps=row["rejected"],
        lost_steps=lost,
        corrected_exits=fixes,
    )


def compare(rows, design, ids):
    runs = list(assignments(design))
    ids = tuple(sorted(ids))
    expected = {(i, arm, seed) for i in ids for _, arm, seed in runs}
    cells = {(r["lite_id"], r["arm"], r["seed"]): r for r in rows}
    if (
        not ids or len(set(ids)) != len(ids)
        or design == "full" and ids != tuple(range(165))
        or not set(ids) <= set(range(165))
        or len(rows) != len(cells)
        or cells.keys() != expected
        or any(r["credit"] not in (0, 1) for r in rows)
    ):
        raise ValueError("Repair contrast requires every assigned observation exactly once")
    repeats = len(runs) // 2
    pairs = len(ids) * repeats
    effects, tasks = [], []
    for outcome in OUTCOMES:
        totals = {arm: Counter() for arm in ARMS}
        for (task, arm, _), row in cells.items():
            totals[arm][task] += row[outcome]
        shipped, repaired = (totals[arm] for arm in ARMS)
        d = [repaired[i] - shipped[i] for i in ids]
        lo, hi = bootstrap(d, repeats)
        effects.append(dict(
            mode="on", outcome=outcome, n_tasks=len(ids), pairs=pairs,
            shipped=sum(shipped.values()) / pairs, repaired=sum(repaired.values()) / pairs,
            delta=sum(d) / pairs, lo=lo, hi=hi,
        ))
        if outcome == "credit":
            tasks = [dict(lite_id=i, pairs=repeats, shipped=shipped[i],
                          repaired=repaired[i], delta=diff / repeats) for i, diff in zip(ids, d)]
            primary = dict(design=design, p=sign_flip(d), gains=sum(x > 0 for x in d),
                           losses=sum(x < 0 for x in d), ties=d.count(0))
    return effects, tasks, primary


def path_credits(rows, paths):
    """Describe paired credits after compare validates both arms and the task set."""
    cells = {(r["lite_id"], r["seed"], r["arm"]): r for r in rows}
    counts = {}
    corrected = Counter()
    for path in paths:
        key = path["lite_id"], path["seed"]
        shipped, repaired = (cells.pop((*key, arm)) for arm in ARMS)
        pair = shipped["credit"], repaired["credit"]
        counts.setdefault(path["first_difference"], Counter())[pair] += 1
        if repaired["corrected_exits"]:
            corrected[pair] += 1
    if cells:
        raise ValueError("Unpaired repair episodes")
    # Corrected exits overlap the first-difference groups.
    counts["corrected_exit"] = corrected
    for group, c in counts.items():
        yield dict(group=group, pairs=sum(c.values()), both_credited=c[1, 1],
                   gained=c[0, 1], lost=c[1, 0], neither=c[0, 0])


def mechanisms(rows):
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        stops = Counter(r["stop"] for r in group)
        row = dict(arm=arm, episodes=len(group),
                   any_lost=sum(r["lost_steps"] > 0 for r in group),
                   any_cut=sum(r["truncated"] > 0 for r in group))
        for key in ("steps", "rejected", "truncated", "lost_steps", "corrected_exits",
                    "execution_errors", "prompt_tokens", "completion_tokens"):
            row[key] = sum(r[key] for r in group)
        for label in ("exit", "limit", "repeat", "parse", "context"):
            row["stop_" + label] = stops[label]
        yield row
