"""Build a separate runner with the patch, retaining the reference runner."""

from pathlib import Path
import argparse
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--build", type=Path)
    command.add_argument("--replay", type=Path)
    args = parser.parse_args()
    if args.build:
        build(args.build)
    else:
        replay_table(args.replay)
