"""Connect the credited grade to the region line and the state receipts."""

import json
from pathlib import Path
from unittest import TestCase

from address_grade import evidence, findings

CASE = Path(__file__).resolve().parent / "results/order-trials/G3b/g3b-1304-clear"


class AddressGrade(TestCase):
    def setUp(self):
        self.e, self.a, self.b = [
            json.loads((CASE / f"{name}.json").read_bytes())
            for name in ("episode", "before", "after")
        ]

    def test_different_city(self):
        r = evidence(self.e, self.a, self.b)
        self.assertEqual(r["requested_city"], r["observed_region"])
        self.assertEqual(r["changed_orders"], [299])
        self.assertEqual(r["matching_after"], [])
        self.assertIn("Oakland, New York, 10001", findings(r))

    def test_city_correct(self):
        self.e["page_evidence"][0] = self.e["page_evidence"][0].replace(
            "Oakland", "New York"
        )
        with self.assertRaisesRegex(ValueError, "street, city"):
            evidence(self.e, self.a, self.b)

    def test_different_address(self):
        self.e["steps"][3]["element"] = "27"
        with self.assertRaisesRegex(ValueError, "billing edit"):
            evidence(self.e, self.a, self.b)

    def test_independent_match(self):
        self.b["state"]["address"] = [299]
        with self.assertRaisesRegex(ValueError, "Independent order"):
            evidence(self.e, self.a, self.b)


class FieldCheck(TestCase):
    def setUp(self):
        self.root = CASE.parent
        self.rows = []
        for trial, seed, arm, order, save in (
            ("g3b-1310-retain", 1310, "retain", 302, 7),
            ("g3b-1311-clear", 1311, "clear", 299, 8),
            ("g3b-1317-retain", 1317, "retain", 302, 8),
        ):
            self.rows.append(
                dict(
                    trial=trial,
                    task_id=125,
                    seed=seed,
                    arm=arm,
                    changed=[order],
                    grade=int(arm == "clear"),
                    attempt_steps=[save],
                    target_updated=False,
                    claim=True,
                )
            )

    def test_claim_and_confirmation(self):
        from company_cases import selected_examples, findings

        cases = selected_examples(self.root, self.rows)
        self.assertEqual(
            [c["full_line_on_target"] for c in cases], [True, False, False]
        )
        self.assertEqual([c["edited_order"] for c in cases], [299, 302, 302])
        self.assertIn("remains unconfirmed", findings(cases))
        self.assertIn("actually #000000302", findings(cases))
        cases[-1]["answer"] = "Updated #302."
        with self.assertRaisesRegex(ValueError, "order numbers"):
            findings(cases)

    def test_different_changed_order(self):
        from company_cases import selected_examples

        self.rows[0]["changed"] = [299]
        with self.assertRaisesRegex(ValueError, "Order read"):
            selected_examples(self.root, self.rows)

    def test_wrong_field(self):
        from company_cases import company

        row = self.rows[1]
        e, pre, post = [
            json.loads((self.root / row["trial"] / f"{k}.json").read_bytes())
            for k in ("episode", "before", "after")
        ]
        st = e["steps"][-3]["state"]
        st["html"] = st["html"].replace("Company", "City")
        with self.assertRaisesRegex(ValueError, "Company field"):
            company(row, e, pre, post)
