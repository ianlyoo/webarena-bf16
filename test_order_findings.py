"""Keep the published text tied to allocation-level evidence."""

from unittest import TestCase

from order_findings import findings, paired_result
from order_summary import summarize, arm_summary
from test_order_summary import trials


class ReportTest(TestCase):
    def test_partial_grid_distinguishes_no_rows_from_no_grid(self):
        rows = trials()
        clear = [r for r in rows if r["arm"] == "clear"]
        for row, ids in zip(clear, [[], [65, 299], [65, 299]]):
            row.update(visible=True, first_grid_ids=ids, target_id_in_grid=False)
        text = findings({"G1": summarize("G1", 30, rows)})
        self.assertIn("No grid in model input | 27 | 30", text)
        self.assertIn("none (1) / 65, 299 (2) | —", text)
        self.assertIn("Requested ID in first grid input | 0/3 | —", text)

    def test_no_first_target_is_a_result(self):
        report = summarize("G1", 30, trials(hits=0))
        result = paired_result(report)
        self.assertIn("neither for 30", result)
        self.assertIn("0.0 percentage points", result)
        self.assertIn("p = 1)", result)
        self.assertIn("leaves the direction open", result)
        self.assertNotIn("matching filter", findings({"G1": report}))

    def test_missing_outcome_withholds_test(self):
        rows = trials()
        rows[0].update(target_first=None, missing_reason="unreadable")
        report = summarize("G1", 30, rows)
        text = paired_result(report)
        self.assertIn("Incomplete", text)
        self.assertNotIn("McNemar", text)
        self.assertNotIn("p =", text)

    def test_later_control_uses_earlier_subset(self):
        rows = trials()
        data = summarize("G3a", 30, trials("G3a"))
        data["earlier_clear"] = arm_summary(
            [r for r in rows if r["seed"] <= 1220 and r["arm"] == "clear"]
        )
        text = findings({"G3a": data})
        self.assertIn("Assigned | 20 | 20", text)
        self.assertIn("Later matching filter", text)
        self.assertNotIn("p =", text)
        self.assertNotIn("Assigned | 30", text)

    def test_strong_direction_and_task_separation(self):
        report = summarize("G3b", 30, trials("G3b", hits=30))
        text = findings({"G3b": report})
        self.assertIn("on order 299", text)
        self.assertIn("opened first more often", text)
        self.assertNotIn("on order 307", text)
