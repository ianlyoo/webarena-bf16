"""Exact two-sided paired comparisons and a fixed-suite replication interval."""

from collections import Counter
from itertools import combinations
from statistics import mean, stdev
from math import sqrt


def exact(deltas):
    """Null sign distribution of the absolute sum, conditioning on magnitudes."""
    distribution = Counter({0: 1})
    observed = 0
    for d in deltas:
        if not d:
            continue
        observed += d
        nxt = Counter()
        for s, count in distribution.items():
            nxt[s + d] += count
            nxt[s - d] += count
        distribution = nxt
    return sum(n for d, n in distribution.items() if abs(d) >= abs(observed)) / sum(
        distribution.values()
    )


def holm(p_values):
    largest = 0
    result = {}
    for n, (name, p) in enumerate(sorted(p_values.items(), key=lambda pair: pair[1])):
        largest = max(largest, (len(p_values) - n) * p)
        result[name] = min(1, largest)
    return result


def matched(runs):
    ids = sorted(runs[0])
    if not ids or any(
        sorted(run) != ids or not set(run.values()) <= {0, 1} for run in runs
    ):
        raise ValueError("Incomplete or nonbinary matched outcomes")
    return ids


def rate_summary(runs):
    if len(runs) != 3:
        raise ValueError("The planned run interval requires three seeds")
    ids = matched(runs)
    counts = [sum(run.values()) for run in runs]
    rates = [100 * x / len(ids) for x in counts]
    m, sd = mean(rates), stdev(rates)
    width = 4.302653 * sd / sqrt(3)
    totals = {i: sum(run[i] for run in runs) for i in ids}
    return dict(
        counts=counts,
        rates_pct=rates,
        mean_pct=m,
        sd_pp=sd,
        range_pct=[min(rates), max(rates)],
        interval_pct=[max(0, m - width), min(100, m + width)],
        always=[i for i, x in totals.items() if x == len(runs)],
        never=[i for i, x in totals.items() if x == 0],
        sometimes=[i for i, x in totals.items() if 0 < x < len(runs)],
        flips=[sum(a[i] != b[i] for i in ids) for a, b in combinations(runs, 2)],
    )


def contrast(base, arm, blocks):
    if len(base) != len(arm) or not base:
        raise ValueError("Pair by seed")
    ids = matched([*base, *arm])
    rows = []
    total = Counter()
    for a, b in zip(base, arm):
        d = {i: b[i] - a[i] for i in ids}
        total.update(d)
        rows.append(
            dict(
                gained=[i for i in ids if d[i] > 0],
                lost=[i for i in ids if d[i] < 0],
                both=sum(a[i] == b[i] == 1 for i in ids),
                neither=sum(a[i] == b[i] == 0 for i in ids),
                delta_pp=100 * sum(d.values()) / len(ids),
                exact_mcnemar_p=exact(d.values()),
            )
        )
    grouped = Counter()
    for i in ids:
        grouped[blocks[i]] += total[i]
    diffs = [r["delta_pp"] for r in rows]
    return dict(
        by_seed=rows,
        mean_pp=mean(diffs),
        range_pp=[min(diffs), max(diffs)],
        exact_task_p=exact(total.values()),
        exact_block_p=exact(grouped.values()),
    )
