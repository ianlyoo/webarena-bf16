import unittest
from contrasts import exact, holm, rate_summary, contrast


class PairedTests(unittest.TestCase):
    def test_signs(self):
        self.assertEqual(exact([0, 0]), 1)
        self.assertEqual(exact([1] * 6), 1 / 32)
        self.assertEqual(exact([1, -1, 1, 0]), 1)
        self.assertEqual(exact([3, 1, -1]), 0.75)
        self.assertEqual(exact([3, 3]), 0.5)
        self.assertEqual(
            holm({"a": 0.02, "b": 0.01, "c": 1}), {"a": 0.04, "b": 0.03, "c": 1}
        )

    def test_run_interval(self):
        runs = [{0: 1, 1: 0, 2: 0}, {0: 1, 1: 1, 2: 0}, {0: 1, 1: 0, 2: 0}]
        summary = rate_summary(runs)
        self.assertEqual(summary["always"], [0])
        self.assertEqual(summary["sometimes"], [1])
        self.assertEqual(summary["never"], [2])
        self.assertEqual(summary["flips"], [1, 0, 1])
        self.assertAlmostEqual(summary["mean_pct"], 400 / 9)
        self.assertAlmostEqual(summary["sd_pp"], 19.24500897)
        self.assertEqual(summary["interval_pct"][0], 0)
        with self.assertRaises(ValueError):
            rate_summary([runs[0], runs[1], {0: 1}])

    def test_repeated_ids_are_not_independent_pairs(self):
        off = [{0: 0, 1: 1, 2: 0}] * 3
        on = [{0: 1, 1: 1, 2: 1}] * 3
        output = contrast(off, on, {0: "map", 1: "store", 2: "map"})
        self.assertEqual(output["by_seed"][0]["gained"], [0, 2])
        self.assertEqual(output["by_seed"][0]["lost"], [])
        self.assertEqual(output["exact_task_p"], 0.5)
        self.assertEqual(output["exact_block_p"], 1)
        with self.assertRaises(ValueError):
            contrast(off, on[:-1], {})
