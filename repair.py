"""Build a separate runner with the patch, retaining the reference runner."""

from pathlib import Path
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from prepare import ROOT


def build(dst):
    dst.mkdir(parents=True)
    for file in ROOT.iterdir():
        if file.is_file() and file.suffix in {".py", ".json", ".csv", ".txt", ".php"}:
            shutil.copyfile(file, dst / file.name)
    cache = dst / ".cache"
    shutil.copytree(
        ROOT / ".cache/eval",
        cache / "eval",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (cache / "nltk").symlink_to(ROOT / ".cache/nltk", target_is_directory=True)
    subprocess.run(["git", "apply", str(ROOT / "contract.patch")], cwd=dst, check=True)


def replay_table(out):
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "runner"
        build(dst)
        subprocess.run(
            [
                sys.executable,
                str(dst / "action_replay.py"),
                str(ROOT / "results/replication"),
                str(out.resolve()),
            ],
            cwd=dst,
            check=True,
        )


def check_repaired(episodes, *, rubrics=True):
    """Use a separate interpreter so the reference parser remains unmodified."""
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "runner"
        build(dst)
        command = [sys.executable, str(dst / "repair.py"), "--check-answers"]
        if rubrics:
            command.extend(["--coverage", str(dst / "coverage.json")])
        subprocess.run(
            command,
            cwd=dst,
            input=json.dumps(list(episodes)).encode(),
            check=True,
        )
        if rubrics:
            return json.loads((dst / "coverage.json").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--build", type=Path)
    command.add_argument("--replay", type=Path)
    command.add_argument("--check-answers", action="store_true")
    parser.add_argument("--coverage", type=Path)
    args = parser.parse_args()
    if args.build:
        build(args.build)
    elif args.replay:
        replay_table(args.replay)
    else:
        from protocol import params
        from repeated_runs import check_answers, check_rubrics

        records = json.load(sys.stdin)
        if not records or any(
            e["settings"] != params(e["settings"]["seed"], True)
            or e["settings"]["max_tokens"] is not None for e in records
        ):
            raise ValueError("Expected repaired thinking records")
        check_answers(records)
        group = {e["task_id"]: e for e in records}
        if len(group) != len(records):
            raise ValueError("Duplicate trial in repair replay")
        if args.coverage:
            args.coverage.write_text(json.dumps(check_rubrics(group)))
