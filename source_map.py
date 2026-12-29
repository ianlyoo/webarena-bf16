"""Resolve raw runner IDs and check the inputs recorded at each revision."""

import csv
import hashlib
import re
import subprocess
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNNER_FILES = (
    "address_fields.php",
    "allocation.csv",
    "backends.lock",
    "blind.py",
    "browser_scope.py",
    "check_address.php",
    "check_cancellation.php",
    "check_cross_site.py",
    "check_places.py",
    "check_routes.py",
    "check_terms.py",
    "check_tiles.py",
    "confirmation.py",
    "context_grade.py",
    "control_places.py",
    "design.json",
    "exit_probe.py",
    "judge.py",
    "map.conf",
    "map.yaml",
    "map_data.lock",
    "map_front.py",
    "order_fixture.php",
    "order_fixture.py",
    "order_trials.py",
    "order_views.py",
    "prepare.py",
    "protocol.py",
    "release_pages.py",
    "replay.py",
    "replication.py",
    "requirements.in",
    "requirements.txt",
    "reset_sites.sh",
    "routes.sh",
    "run_block.py",
    "sequence.py",
    "serve.py",
    "server_record.py",
    "site_check.py",
    "sites.sh",
    "smoke.py",
    "study.py",
    "suite-order.json",
    "tables/exit-plan.csv",
    "task-index.csv",
    "task_index.py",
    "tiles.sh",
    "webrl-intro.txt",
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


@cache
def source_digest(commit):
    entries = git("ls-tree", "-rz", "--full-tree", commit, "--", *RUNNER_FILES)
    return hashlib.sha256(entries).hexdigest()


def check_map(stream):
    rows = csv.DictReader(stream)
    if rows.fieldnames != ["as_run", "published", "source_sha256"]:
        raise ValueError("Invalid runner crosswalk columns")
    history = set(git("rev-list", "HEAD").decode().splitlines())
    aliases = {}
    for row in rows:
        raw, target = row["as_run"], row["published"]
        if None in row or not re.fullmatch("[a-f0-9]{40}", raw) or raw in aliases:
            raise ValueError(f"Invalid or repeated as-run revision {raw}")
        if target not in history:
            raise ValueError(f"Missing published revision {target}. Use a full clone.")
        if source_digest(target) != row["source_sha256"]:
            raise ValueError(f"Runner inputs differ at {target}")
        aliases[raw] = target
    if not aliases:
        raise ValueError("Empty runner crosswalk")
    return aliases


@cache
def published():
    with (ROOT / "commit-map.csv").open(newline="") as stream:
        return check_map(stream)
