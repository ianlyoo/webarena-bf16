import json
from pathlib import Path
from unittest import TestCase

from order_views import inspect, exposure


class ScreenTest(TestCase):
    def record(self, i):
        return json.loads(
            (Path(__file__).parent / f"results/primary/{i:03}.json").read_text()
        )

    def test_first_order(self):
        r = inspect(self.record(115), 307)
        self.assertEqual(r["first_open"], 302)
        self.assertEqual(r["first_step"], 5)
        self.assertEqual(r["first_grid"]["rows"], [302])
        self.assertIsNone(r["first_target"])
        self.assertEqual(inspect(self.record(110), 302)["first_target"], 8)

    def test_dashboard_and_customer_search_are_not_order_grids(self):
        for i in (113, 114):
            self.assertIsNone(inspect(self.record(i))["first_grid"])
        self.assertEqual(exposure({110: self.record(110)})[0]["grid"], "clear")

    def test_last_page_and_conflict(self):
        state = self.record(115)["steps"][4]["state"]
        r = inspect(dict(steps=[], final_state=state))
        self.assertEqual(r["first_open"], 302)
        self.assertFalse(r["ambiguous"])
        altered = dict(state, url=state["url"].replace("/302/", "/307/"))
        self.assertTrue(inspect(dict(steps=[], final_state=altered))["ambiguous"])
