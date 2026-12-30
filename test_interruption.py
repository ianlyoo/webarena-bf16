import json
from pathlib import Path
from unittest import TestCase

from interruption import excluded_attempt

ROOT = Path(__file__).resolve().parent / "results" / "replication"


class InterruptedRun(TestCase):
    def setUp(self):
        folder = ROOT / "thinking42"
        self.record = json.loads((folder / "interruption.json").read_bytes())
        self.reset = json.loads((folder / "store.json").read_bytes())
        self.runner = json.loads((ROOT / "manifest.json").read_bytes())["runners"]["thinking42"]
        self.servers = {f.stem for f in (ROOT / "servers").glob("*.json")}

    def check(self):
        return excluded_attempt(self.record, self.reset, self.runner, self.servers)

    def test_first_attempt_is_separate(self):
        report = self.check()
        self.assertEqual(len(report["completed"]), 16)
        self.assertEqual(report["in_flight"], [41, 44, 98])
        self.assertEqual(report["responses"], 160)
        self.assertEqual(report["fresh_services"], 3)

    def test_reject_reuse(self):
        self.reset["services"][0]["instance"] = self.record["reset"]["services"][0]["instance"]
        with self.assertRaisesRegex(ValueError, "fresh services"):
            self.check()

    def test_reject_misclassified_inflight(self):
        self.record["tasks"][-1]["completed"] = True
        with self.assertRaisesRegex(ValueError, "in-flight"):
            self.check()

    def test_reject_missing_first_task(self):
        self.record["tasks"].pop(0)
        with self.assertRaisesRegex(ValueError, "prefix"):
            self.check()

    def test_reject_premature_reset(self):
        self.record["failure_recorded_utc"] = self.reset["ready_utc"]
        with self.assertRaisesRegex(ValueError, "chronology"):
            self.check()
