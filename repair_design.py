"""Define the comparison before reading outcomes. Keep the original site order."""

from exit_cohort import allocation


def assignments(design):
    if design == "full":
        for seed in (42, 43, 44):
            yield f"e1on{seed}", "shipped", seed
            yield f"e2repaired{seed}", "repaired", seed
    elif design == "cohort":
        for row in allocation():
            arm, seed = row["arm"], row["seed"]
            yield f"e2{arm}{seed}", arm, seed
    else:
        raise ValueError("Unknown repair study")


def conditions(design):
    return {
        name: dict(seed=seed, thinking=True, repaired=arm == "repaired")
        for name, arm, seed in assignments(design)
        if name.startswith("e2")
    }


def layout(schedule, ids):
    """Filter lanes without moving joint episodes ahead of their prerequisites."""
    keep = set(ids)
    chosen = []
    order = []
    for block, lanes in schedule:
        remaining = {}
        for key, tasks in lanes.items():
            subset = [task for task in tasks if task in keep]
            if subset:
                remaining[key] = subset
                chosen.extend(subset)
        if remaining:
            order.append((block, remaining))
    if not keep or sorted(chosen) != sorted(keep) or len(keep) != len(ids):
        raise ValueError("Invalid repair task selection")
    return order
