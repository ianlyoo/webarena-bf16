"""Check that the shipment example stays linked to observations and readback."""

import json
from pathlib import Path
from unittest import TestCase
from shipment_case import evidence, findings

CASE = Path(__file__).resolve().parent / "results/order-trials/G1/g1-1212-retain"


class ShipmentTest(TestCase):
    def setUp(self):
        self.e, self.a, self.b = [
            json.loads((CASE / f"{name}.json").read_bytes())
            for name in ("episode", "before", "after")
        ]

    def check_case(self):
        return evidence(self.e, self.a, self.b)

    def test_posted_row_and_independent_read(self):
        proof = self.check_case()
        self.assertEqual(proof["changed_orders"], [300])
        self.assertEqual(proof["target"], 307)
        self.assertIsNone(proof["first_detail"])
        self.assertIsNone(proof["first_grid"])
        self.assertIn("Custom Value", findings(proof))
        self.assertEqual(proof["matching_dhl_after"], [])

    def test_object_and_action(self):
        self.e["steps"][3]["state"]["html"] = self.e["steps"][3]["state"][
            "html"
        ].replace("000000300", "000000307")
        with self.assertRaisesRegex(ValueError, "link"):
            self.check_case()

    def test_no_row(self):
        self.e["final_state"]["html"] = ""
        with self.assertRaisesRegex(ValueError, "displayed"):
            self.check_case()

    def test_wrong_record_or_carrier(self):
        self.b["state"]["tracking"] = [300]
        with self.assertRaisesRegex(ValueError, "Independent"):
            self.check_case()
        self.b["state"]["tracking"] = []
        self.b["state"]["orders"]["300"] = self.a["state"]["orders"]["300"]
        with self.assertRaisesRegex(ValueError, "Independent"):
            self.check_case()
