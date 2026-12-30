from unittest import TestCase

from order_analysis import paired, tails
from order_trials import assignments


class Allocation(TestCase):
    def test_plans(self):
        schedule = assignments("G1", 30)
        self.assertEqual(len(schedule), 60)
        self.assertEqual(assignments("G1", 20), schedule[:40])
        self.assertEqual(len({s["trial"] for s in schedule}), 60)
        self.assertEqual(
            sorted(set(s["seed"] for s in schedule)), list(range(1201, 1231))
        )
        self.assertEqual(
            [r["seed"] for r in assignments("G3a", 30)], list(range(1201, 1221))
        )
        self.assertEqual(len(assignments("G3b", 30)), 40)

    def test_exact(self):
        for g, l, want in [
            (6, 0, 0.03125),
            (5, 0, 0.0625),
            (8, 1, 0.0390625),
            (0, 0, 1),
        ]:
            rows = assignments("G1", 20)
            for r in rows:
                k = r["seed"] - 1201
                r["target_first"] = k < g if r["arm"] == "clear" else g <= k < g + l
            report = paired(rows)
            self.assertEqual(report["exact_mcnemar"], want)
            self.assertEqual(report["difference"], (g - l) / 20)
            with self.assertRaises(ValueError):
                paired(rows[:-1])
            with self.assertRaises(ValueError):
                paired(rows + rows)

    def test_interval(self):
        self.assertAlmostEqual(tails(0, 30)[1], 1 - 0.0125 ** (1 / 30))
        self.assertAlmostEqual(tails(30, 30)[0], 0.0125 ** (1 / 30))
