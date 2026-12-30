"""Test the published aggregates without case-level author labels."""
from pathlib import Path
import json
from unittest import TestCase

from grader_audit import author_reading


class AuthorCounts(TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parent
        self.counts = json.loads((root / "results/reader/author-counts.json").read_bytes())
        audit = json.loads((root / "tables/reader-audit.json").read_bytes())
        self.args = (audit["passes"], audit["concordant"]["pass"])

    def test_groups(self):
        out = author_reading(self.counts, *self.args)
        self.assertEqual(out["confirmed"], out["credited_read"] + out["contrast_read"])
        self.assertEqual(out["credited_read"], self.args[0])

    def test_exact_counts(self):
        for invalid in (-1, 1.0, True, 100):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.counts["contrast_labels"]["supported"] = invalid
                author_reading(self.counts, *self.args)

    def test_split_cannot_exceed_reader_disagreements(self):
        pairs = self.counts["author_contradictions_by_reader_pair"]
        limit = self.args[0] - sum(self.args[1].values())
        excess = limit + 1 - pairs["split"]
        pairs["both_contradicted"] -= excess
        pairs["split"] += excess
        with self.assertRaisesRegex(ValueError, "overlap"):
            author_reading(self.counts, *self.args)
