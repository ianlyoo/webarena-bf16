"""Generate the public task crosswalk from the pinned release, without answer keys."""

import csv
import io
import json
from urllib.parse import urlsplit

from prepare import ROOT
from study import get_site_comb_from_filepath, group, tasks
from verify import PORTS


def index_csv():
    design = json.loads((ROOT / "design.json").read_text())
    file = io.StringIO()
    rows = csv.writer(file, lineterminator="\n")
    rows.writerow(
        [
            "lite_id",
            "webarena_id",
            "start_site",
            "sites",
            "login_sites",
            "pages",
            "evaluator",
            "group",
            "paired_block",
        ]
    )
    for i, t in tasks.items():
        starts = t["start_url"].split(" |AND| ")
        login = (
            get_site_comb_from_filepath(t["storage_state"])
            if t["storage_state"]
            else []
        )
        paired = next((b for b in ["core", "extra"] if i in design["paired_" + b]), "")
        rows.writerow(
            [
                i,
                t["old_task_id"],
                PORTS[urlsplit(starts[0]).port],
                "+".join(t["sites"]),
                "+".join(login),
                len(starts),
                "+".join(t["eval"]["eval_types"]),
                group(t),
                paired,
            ]
        )
    return file.getvalue()


if __name__ == "__main__":
    (ROOT / "task-index.csv").write_text(index_csv())
