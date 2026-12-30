"""Paired navigation contrasts on one request at a time."""

from math import comb
from order_views import inspect


def tails(x, n):
    # Equal-tailed 97.5% exact binomial interval. Bonferroni across two cells.
    if not 0 <= x <= n or not n:
        raise ValueError("Expected binomial counts")

    def lower(k):
        if k == 0:
            return 0.0
        lo, hi = 0.0, 1.0
        for _ in range(65):
            p = (lo + hi) / 2
            tail = sum(comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(k, n + 1))
            if tail < 0.0125:
                lo = p
            else:
                hi = p
        return lo

    return lower(x), 1 - lower(n - x)


def paired(rows):
    seeds = sorted(set(r["seed"] for r in rows))
    keyed = {(r["seed"], r["arm"]): r for r in rows}
    if (
        not seeds
        or len(rows) != 2 * len(seeds)
        or len(rows) != len(keyed)
        or len(set(r["task_id"] for r in rows)) != 1
        or set(r["arm"] for r in rows) != {"clear", "retain"}
    ):
        raise ValueError("Incomplete or mixed experiment")
    gains, losses, both, neither = [], [], [], []
    for s in seeds:
        a, b = (keyed[s, k]["target_first"] for k in ("clear", "retain"))
        if type(a) is not bool or type(b) is not bool:
            raise ValueError("Missing first-detail outcome")
        (both if a and b else gains if a else losses if b else neither).append(s)
    n = len(seeds)
    g, l = len(gains), len(losses)
    d = g + l
    p = min(1, 2 * sum(comb(d, k) for k in range(min(g, l) + 1)) / 2**d)
    lo1, hi1 = tails(g, n)
    lo2, hi2 = tails(l, n)
    return dict(
        pairs=n,
        both=both,
        neither=neither,
        gains=gains,
        losses=losses,
        difference=(g - l) / n,
        ci95=[lo1 - hi2, hi1 - lo2],
        exact_mcnemar=p,
    )


def outcomes(e, spec, before, after):
    from order_fixture import changed

    target = {115: 307, 125: 299}[spec["task_id"]]
    obs = inspect(e, target)
    grid = obs["first_grid"]
    first = obs["first_open"]
    visible = None
    viewport_ids = None
    if grid and grid["step"] <= len(e["steps"]):
        viewport_ids = grid["rows"]
        arm = spec["arm"]
        expected = {"retain": 302, "clear": None, "match": 307}[arm]
        visible = (
            grid["filters"] == "clear"
            if expected is None
            else grid["order"] == expected
        )
    writes = changed(before, after) if after is not None else None
    field = "tracking" if target == 307 else "address"
    updated = (
        None
        if writes is None
        else (
            target in writes
            and target in after.get(field, [])
            and target not in before.get(field, [])
        )
    )
    later = obs["first_target"]
    cleared = any(
        g["filters"] == "clear" and g["step"] < (later or 0)
        for g in obs["grid_changes"]
    )
    return dict(
        **spec,
        grid_step=grid["step"] if grid else None,
        visible=visible,
        first_grid_ids=viewport_ids,
        grid_history=obs["grid_changes"],
        details=obs["opened"],
        target_id_in_grid=None if viewport_ids is None else target in viewport_ids,
        typed=any(s["action"] == "TYPE" for s in e["steps"]),
        type_executed=any(
            s["action"] == "TYPE" and not s["execution_error"] for s in e["steps"]
        ),
        first_open=first,
        first_step=obs["first_step"],
        target_first=None if obs["ambiguous"] else first == target,
        missing_reason="ambiguous first detail" if obs["ambiguous"] else "",
        none_opened=None if obs["ambiguous"] else first is None,
        opened_302=302 in obs["opened"],
        any_wrong_open=any(i != target for i in obs["opened"]),
        target_seen=later is not None,
        confirmed_step=later,
        recovered=later is not None and spec["arm"] == "retain",
        cleared_before_target=cleared,
        after_wrong=first not in (target, None) and later is not None,
        changed=writes,
        wrong_changes=None if writes is None else [i for i in writes if i != target],
        no_edit=None if writes is None else not writes,
        target_updated=updated,
        grade=e["score"],
        timeout=e["stop"].startswith("Reach max steps"),
        stop=e["stop"],
        decisions=len(e["steps"]),
        prompt_tokens=sum(s["usage"]["prompt_tokens"] for s in e["steps"]),
        generated_tokens=sum(s["usage"]["completion_tokens"] for s in e["steps"]),
    )
