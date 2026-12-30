"""Separate a later visible item from a coincident grade or a similar title."""

from pathlib import Path
import json
from unittest import TestCase

from wishlist_case import evidence, findings

FOLDER = Path(__file__).resolve().parent / "results/replication/suite43"


class WishlistExposure(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.group = {}
        for path in FOLDER.glob("[0-9][0-9][0-9].json"):
            if 37 <= int(path.stem) <= 109:
                e = json.loads(path.read_bytes())
                if e["sites"] == ["shopping"]:
                    cls.group[e["task_id"]] = e

    def test_visible_after_intervening_tasks(self):
        case = evidence(self.group, FOLDER)
        self.assertEqual(len(case["intervening_shopping_ids"]), 25)
        self.assertEqual(case["later_page"], 16)
        self.assertEqual(case["graded"], 109)
        text = findings(case)
        self.assertIn("same plant title", text)
        self.assertIn(f"clicked {case['next_action']}", text)
        self.assertIn(f"Lite {case['graded']}, the field used for grading", text)

    def test_requires_original_model_input(self):
        changed = dict(self.group)
        steps = list(self.group[104]["steps"])
        steps[15] = dict(steps[15], messages_sha256="0" * 64)
        changed[104] = dict(changed[104], steps=steps)
        with self.assertRaisesRegex(ValueError, "Input mismatch"):
            evidence(changed, FOLDER)

    def test_grade_alone_is_insufficient(self):
        changed = dict(self.group)
        changed[109] = dict(changed[109], page_evidence=["Requested item"])
        with self.assertRaisesRegex(ValueError, "grading field"):
            evidence(changed, FOLDER)
