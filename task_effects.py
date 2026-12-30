"""Repeated binary outcomes. Retain all nested runs when resampling a task."""

from collections import Counter
from math import comb
from random import Random


def sign_flip(differences):
    """Exact two-sided random-sign distribution on integer pass differences."""
    counts = {0: 1}
    for size, n in Counter(abs(x) for x in differences if x).items():
        updated = Counter()
        for k in range(n + 1):
            for total, weight in counts.items():
                updated[total + (2 * k - n) * size] += weight * comb(n, k)
        counts = updated
    observed = abs(sum(differences))
    return sum(v for k, v in counts.items() if abs(k) >= observed) / sum(
        counts.values()
    )


def bootstrap(differences, repeats=3):
    rng = Random(116001)
    n = len(differences)
    totals = sorted(
        sum(differences[rng.randrange(n)] for _ in range(n)) for _ in range(20_000)
    )
    return totals[499] / (repeats * n), totals[19499] / (repeats * n)


def estimate(rows, site):
    ids = sorted({r["lite_id"] for r in rows})
    cells = {(r["lite_id"], r["arm"], r["seed"]): r["credit"] for r in rows}
    if (
        not ids
        or len(cells) != len(rows)
        or set(cells)
        != {
            (i, arm, seed)
            for i in ids
            for arm in ("off", "on")
            for seed in (42, 43, 44)
        }
        or not set(cells.values()) <= {0, 1}
    ):
        raise ValueError("Expected six binary observations per task")
    counts = {
        arm: [sum(cells[i, arm, s] for s in (42, 43, 44)) for i in ids]
        for arm in ("off", "on")
    }
    off, on = map(sum, (counts["off"], counts["on"]))
    diffs = [b - a for a, b in zip(counts["off"], counts["on"])]
    lo, hi = bootstrap(diffs)
    n = 3 * len(ids)
    return dict(
        site=site,
        n_tasks=len(ids),
        off_passes=off,
        on_passes=on,
        off_rate=off / n,
        on_rate=on / n,
        delta=(on - off) / n,
        lo=lo,
        hi=hi,
        p=sign_flip(diffs) if site == "All" else "",
        gains=sum(d > 0 for d in diffs),
        losses=sum(d < 0 for d in diffs),
        ties=diffs.count(0),
    )


def record(e, site):
    settings = e["settings"]
    steps = e["steps"]
    use = [s["usage"] for s in steps]
    reasoning = [
        (u.get("completion_tokens_details") or {}).get("reasoning_tokens") for u in use
    ]
    stops = {
        "exit": "exit",
        "Input exceeds context": "context",
        "Reach max steps 30": "limit",
        "Same action for 5 times": "repeat",
        "Failed to parse actions for 5 times": "parse",
    }
    return dict(
        lite_id=e["task_id"],
        arm="on" if settings["chat_template_kwargs"]["enable_thinking"] else "off",
        seed=settings["seed"],
        site=site,
        credit=e["score"],
        steps=len(steps),
        stop=stops[e["stop"]],
        rejected=sum(bool(s["parse_error"]) for s in steps),
        truncated=sum(s["finish"] == "length" for s in steps),
        execution_errors=sum(bool(s.get("execution_error")) for s in steps),
        prompt_tokens=sum(u["prompt_tokens"] for u in use),
        completion_tokens=sum(u["completion_tokens"] for u in use),
        reasoning_tokens=sum(reasoning) if None not in reasoning else "",
        wall_s=e["wall_s"],
    )


def cells_by_seed(rows):
    pairs = {(r["lite_id"], r["arm"], r["seed"]): r["credit"] for r in rows}
    ids = sorted({r["lite_id"] for r in rows})
    for seed in (42, 43, 44):
        table = Counter((pairs[i, "off", seed], pairs[i, "on", seed]) for i in ids)
        gain, loss = table[0, 1], table[1, 0]
        d = gain + loss
        yield dict(
            seed=seed,
            both=table[1, 1],
            neither=table[0, 0],
            gained=gain,
            lost=loss,
            p=min(1, 2 * sum(comb(d, k) for k in range(min(gain, loss) + 1)) / 2**d),
        )
