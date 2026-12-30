from unittest import TestCase
from order_trials import assignments
from order_summary import summarize


def trials(condition="G1", hits=15):
    rows = assignments(condition, 30)
    for r in rows:
        target = {115: 307, 125: 299}[r["task_id"]]
        hit = r["arm"] != "retain" and r["seed"] % 100 <= hits
        r.update(
            target_first=hit,
            first_open=target if hit else None,
            none_opened=not hit,
            visible=None,
            timeout=not hit,
        )
    return rows


class Summaries(TestCase):
    def test_prespecified_threshold_and_ties(self):
        self.assertFalse(summarize("G1", 30, trials(hits=14))["lead_with_episode"])
        self.assertTrue(summarize("G1", 30, trials(hits=15))["lead_with_episode"])
        rows = trials(hits=30)
        for r in rows:
            r.update(target_first=True, first_open=307, none_opened=False)
        summary = summarize("G1", 30, rows)
        self.assertTrue(summary["lead_with_episode"])
        self.assertEqual(summary["paired"]["difference"], 0)
        self.assertEqual(summary["paired"]["exact_mcnemar"], 1)

    def test_missing_pair_zero_vs_missing(self):
        rows = trials()
        self.assertEqual(summarize("G1", 30, rows)["paired"]["difference"], 0.5)
        for r in rows:
            if r["seed"] == 1201:
                r.update(target_first=None, missing_reason="incomplete trace")
        summary = summarize("G1", 30, rows)
        self.assertIsNone(summary["paired"])
        self.assertFalse(summary["lead_with_episode"])
        self.assertEqual(summary["difference_bounds"], [13 / 30, 15 / 30])
        self.assertEqual(
            summary["arms"]["clear"]["outcomes"]["target_updated"]["unknown"], 30
        )

    def test_preserve_allocation(self):
        for rows in (trials()[:-1], trials()[::-1], trials("G3b")):
            with self.assertRaises(ValueError):
                summarize("G1", 30, rows)
        rows = trials()
        rows[0]["visible"] = False
        with self.assertRaisesRegex(ValueError, "mismatch"):
            summarize("G1", 30, rows)

    def test_secondary_requests_apart(self):
        report = summarize("G3b", 30, trials("G3b"))
        self.assertEqual(report["paired"]["pairs"], 20)
        self.assertNotIn("lead_with_episode", report)
        self.assertEqual(set(summarize("G3a", 30, trials("G3a"))), {"arms"})
