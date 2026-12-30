"""Summarize all assigned starts, retaining unknowns and unobserved partners."""

from collections import Counter
from statistics import mean
from order_analysis import paired
from order_trials import assignments

BINARY = (
    "target_first",
    "none_opened",
    "opened_302",
    "any_wrong_open",
    "target_seen",
    "recovered",
    "cleared_before_target",
    "after_wrong",
    "no_edit",
    "target_updated",
    "claim",
    "unsupported_claim",
    "wrong_write",
    "attempted_write",
    "typed",
    "type_executed",
    "target_id_in_grid",
    "login_at_grading",
    "grade",
    "timeout",
)
COSTS = ("decisions", "prompt_tokens", "generated_tokens")


def arm_summary(rows):
    def count(key):
        values = [r[key] for r in rows if r.get(key) is not None]
        if not set(values) <= {0, 1}:
            raise ValueError(f"Non-binary endpoint {key}")
        return dict(yes=sum(values), n=len(values), unknown=len(rows) - len(values))

    def costs(key):
        values = [r[key] for r in rows if r.get(key) is not None]
        return dict(
            n=len(values), total=sum(values), mean=mean(values) if values else None
        )

    valid = [r for r in rows if r.get("target_first") is not None]
    grids = Counter(
        tuple(r["first_grid_ids"]) for r in rows if r.get("first_grid_ids") is not None
    )
    others = [
        r for r in valid if not r["target_first"] and r["first_open"] not in (302, None)
    ]
    return dict(
        assigned=len(rows),
        missing=[r["trial"] for r in rows if r.get("target_first") is None],
        outcomes={k: count(k) for k in BINARY},
        first_302=sum(r["first_open"] == 302 for r in valid),
        first_other=len(others),
        view_confirmed=sum(r.get("visible") is True for r in rows),
        no_grid_input=sum(r.get("visible") is None and "first_open" in r for r in rows),
        first_grid_sets=[
            dict(ids=list(ids), trials=n) for ids, n in sorted(grids.items())
        ],
        view_mismatch=[r["trial"] for r in rows if r.get("visible") is False],
        costs={key: costs(key) for key in COSTS},
    )


def summarize(study, n, rows):
    schedule = assignments(study, n)
    if len(schedule) != len(rows):
        raise ValueError("Provide one record per scheduled allocation")
    for spec, r in zip(schedule, rows):
        if any(r.get(k) != v for k, v in spec.items()):
            raise ValueError("Out of order or wrong assignment")
        first = r.get("target_first")
        if first is None:
            if not r.get("missing_reason"):
                raise ValueError("Unexplained missing first detail")
        elif (
            type(first) is not bool
            or first != (r["first_open"] == {115: 307, 125: 299}[r["task_id"]])
            or r["none_opened"] != (r["first_open"] is None)
        ):
            raise ValueError("Inconsistent first detail")
        if r.get("visible") is False and not r.get("view_review"):
            raise ValueError("Unresolved view mismatch")
    arms = {
        arm: arm_summary([r for r in rows if r["arm"] == arm])
        for arm in sorted(set(r["arm"] for r in rows))
    }
    report = dict(arms=arms)
    if study == "G3a":
        return report
    a, b = (arms[k]["outcomes"]["target_first"] for k in ("clear", "retain"))
    size = len(rows) // 2
    report["difference_bounds"] = [
        (a["yes"] - b["yes"] - b["unknown"]) / size,
        (a["yes"] + a["unknown"] - b["yes"]) / size,
    ]
    report["paired"] = None if a["unknown"] + b["unknown"] else paired(rows)
    if study == "G1":
        report["lead_with_episode"] = (
            report["paired"] is not None and 2 * a["yes"] >= size
        )
    return report
