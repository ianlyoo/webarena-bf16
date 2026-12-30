"""Test the distinction between list inputs and final-only screens."""

import json
from pathlib import Path
from unittest import TestCase
from order_history import SEQUENCE, findings, record

ROOT = Path(__file__).resolve().parent / "results"


def load(folder):
    return {i: json.loads((folder / f"{i:03d}.json").read_bytes()) for i in SEQUENCE}


class History(TestCase):
    def test_status_and_filter_type(self):
        series = {"primary": record(load(ROOT / "primary"))}
        for name in ("suite42", "suite43"):
            series[name] = record(load(ROOT / "replication" / name))
        text = findings(series)
        self.assertIn("Discovery | ID: 302 | Canceled | — | ID: 302 | 1 | 302", text)
        self.assertIn("Seed 42 | clear | Pending | — | clear | 308 | 299", text)
        self.assertIn(
            "Seed 43 | Keyword: 302 | Pending | — | Keyword: 302 | 0 | 123", text
        )
        grid = series["suite43"]["records"]["115"]["grids"][0]
        self.assertEqual(grid["visible_ids"], [])
        self.assertEqual(grid["decision"], 3)

    def test_final_grid_is_not_an_input(self):
        group = load(ROOT / "primary")
        trace = group[115]
        trace["final_state"] = trace["steps"][3]["state"]
        trace["steps"] = trace["steps"][:3]
        self.assertFalse(record(group)["records"]["115"]["grids"])

    def test_checks_replay(self):
        group = load(ROOT / "primary")
        group[110]["steps"][0]["messages_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Input mismatch"):
            record(group)
