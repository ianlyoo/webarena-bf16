from unittest import TestCase
from task_effects import sign_flip, estimate, bootstrap


class Effects(TestCase):
    def test_signs(self):
        self.assertEqual(sign_flip([0, 0]), 1)
        self.assertEqual(sign_flip([3, -1, 0]), 1)
        self.assertEqual(sign_flip([1, 1, 1, 1, 1, 1]), 0.03125)
        self.assertEqual(sign_flip([3, 2, -1]), 0.5)
        self.assertEqual(bootstrap([1, 1]), (1 / 3, 1 / 3))

    def test_structure(self):
        pairs = [
            dict(lite_id=i, seed=seed, arm=mode, credit=int(mode == "on" and i == 0))
            for seed in [42, 43, 44]
            for mode in ("off", "on")
            for i in [0, 1]
        ]
        row = estimate(pairs, "All")
        self.assertEqual((row["delta"], row["p"], row["ties"]), (0.5, 1.0, 1))
        self.assertEqual((row["off_passes"], row["on_passes"]), (0, 3))
        with self.assertRaises(ValueError):
            estimate(pairs[1:], "All")
        with self.assertRaises(ValueError):
            estimate(pairs + [pairs[0]], "All")
