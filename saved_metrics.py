"""Read the requested fields on a single address and contrast paired trials."""

from math import sqrt
from order_analysis import paired

OUTCOMES = ("target_first", "verified_save", "wrong_write", "claim")


def read_matches(rows):
    if not rows:
        raise ValueError("Order missing")
    fields = ("street", "city", "state", "zip")
    if any(type(r[k]) is not bool for r in rows for k in fields):
        raise ValueError("Incomplete read")
    return any(all(r[k] for k in fields) for r in rows)


def wilson(x, n):
    z = 1.959963984540054
    p = x / n
    center = p + z * z / (2 * n)
    radius = z * sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return (
        0 if not x else (center - radius) / (1 + z * z / n),
        1 if x == n else (center + radius) / (1 + z * z / n),
    )


def summarize(rows):
    if len(rows) != 108 or len({r["thinking"] for r in rows}) != 1:
        raise ValueError("One complete mode is required")
    mode = "on" if rows[0]["thinking"] else "off"
    rates, effects = [], []
    for outcome in OUTCOMES:
        stats = paired([dict(r, target_first=r[outcome]) for r in rows])
        for arm in ("clear", "retain"):
            count = sum(r[outcome] for r in rows if r["arm"] == arm)
            n = stats["pairs"]
            lo, hi = wilson(count, n)
            rates.append(
                dict(
                    mode=mode,
                    outcome=outcome,
                    arm=arm,
                    n=n,
                    count=count,
                    rate=count / n,
                    lo=lo,
                    hi=hi,
                )
            )
        lo, hi = stats["ci95"]
        effects.append(
            dict(
                mode=mode,
                outcome=outcome,
                pairs=n,
                clear_only=len(stats["gains"]),
                retain_only=len(stats["losses"]),
                delta=stats["difference"],
                lo=lo,
                hi=hi,
                p=stats["exact_mcnemar"],
            )
        )
    return rates, effects
