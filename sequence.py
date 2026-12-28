"""Print the planned collection order, including the unscored pilot."""

import csv
import sys

from verify import DESIGN, task_index


def plan():
    groups = [
        "map" if row["start_site"] in {"Map", "Admin"} else "store"
        for row in task_index()
    ]
    for task in DESIGN["calibration_only"]:
        yield "pilot", task, groups[task]
    primary = DESIGN["primary"]
    tasks = range(primary["first"], primary["last"] + 1)
    for task in sorted(tasks, key=groups.__getitem__):
        yield "primary", task, groups[task]
    for key in ("paired_core", "paired_extra"):
        for name in ("native", "repeat"):
            for task in sorted(
                DESIGN[key], key=groups.__getitem__, reverse=name == "native"
            ):
                yield name, task, groups[task]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout)
    writer.writerow(["condition", "lite_id", "site_group"])
    writer.writerows(plan())
