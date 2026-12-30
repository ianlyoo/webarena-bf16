import collections
import unittest

from sequence import original_order, plan
from verify import DESIGN, task_index


class CollectionOrder(unittest.TestCase):
    def test_readme_starts_with_the_first_primary_record(self):
        from pathlib import Path
        import csv

        root = Path(__file__).resolve().parent
        first = next(i for n, i, _ in plan() if n == "primary")
        with (root / "tables/episodes.csv").open() as f:
            row = next(csv.DictReader(f))
        self.assertEqual((row["phase"], int(row["lite_id"])), ("primary", first))
        readme = (root / "README.md").read_text()
        self.assertIn(f"python3 replay.py results/{row['record']}", readme)
        self.assertIn(f"python3 show_step.py results/{row['record']} 1", readme)
        self.assertIn(f"python check_terms.py --task {first} --collect", readme)
        self.assertIn(f"python study.py {first} --out .scratch/first", readme)

    def test_frozen_blocks(self):
        rows = list(original_order())
        revised = list(plan())
        self.assertEqual([r for r in revised if r[0] != "isolated"], rows)
        self.assertEqual(
            [r[1] for r in revised if r[0] == "isolated"], [30, 33, 47, 101, 108]
        )
        self.assertGreater(
            next(n for n, r in enumerate(revised) if r[0] == "isolated"), 166
        )
        self.assertEqual(
            [(r, i) for r, i, _ in rows[:2]], [("pilot", 8), ("pilot", 21)]
        )
        self.assertEqual([r for r, _, _ in rows[2:167]], ["primary"] * 165)
        self.assertEqual(sorted(i for _, i, _ in rows[2:167]), list(range(165)))
        self.assertEqual(len(rows), 203)
        pos = 167
        for key in ("paired_core", "paired_extra"):
            expected = DESIGN[key]
            for name in ("native", "repeat"):
                block = rows[pos : pos + len(expected)]
                self.assertEqual([r for r, _, _ in block], [name] * len(expected))
                self.assertCountEqual([i for _, i, _ in block], expected)
                pos += len(expected)
        sites = collections.defaultdict(set)
        index = task_index()
        for _, i, group in rows:
            sites[group].update(index[i]["sites"].split("+"))
        self.assertEqual(sites["map"], {"map", "wikipedia", "shopping_admin"})
        self.assertEqual(sites["store"], {"shopping", "reddit", "gitlab"})
        self.assertEqual(sum(a[2] != b[2] for a, b in zip(rows, rows[1:])), 5)
