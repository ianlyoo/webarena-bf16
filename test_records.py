import json
from unittest import TestCase
from order_records import after_open, review, login_at_grading
from order_analysis import outcomes
from order_trials import assignments


class EndpointTest(TestCase):
    def test_control_after_first_detail(self):
        from verify import ROOT

        folder = ROOT / "results/order-trials/G3a"
        row = dict(trial="g3a-1205-match", target_first=True, first_step=4,
                   confirmed_step=4, attempt_steps=[6], claim=True, no_edit=True)
        event, = after_open(folder, [dict(target_first=False), row])
        self.assertEqual(event["controls"], [dict(decision=6, label="Save Order Address")])
        with self.assertRaisesRegex(ValueError, "submission sequence"):
            after_open(folder, [dict(row, attempt_steps=[3])])
        with self.assertRaisesRegex(ValueError, "first detail input"):
            after_open(folder, [dict(row, confirmed_step=7)])

    def test_claim_examples_match_the_named_object(self):
        import csv
        from verify import ROOT

        with (ROOT / "tables/G1-trials.csv").open() as src:
            trials = {r["trial"]: r for r in csv.DictReader(src)}
        examples = [
            ("g1-1218-retain", "order #307 (displayed as 000000302)", "True"),
            ("g1-1230-retain", "order #302", "False"),
        ]
        readme = (ROOT / "README.md").read_text()
        for trial, quote, claim in examples:
            row = trials[trial]
            self.assertIn(quote, row["answer"])
            self.assertIn(f"“{quote}”", readme)
            self.assertEqual(row["claim"], claim)
            self.assertEqual(row["no_edit"], "True")
        self.assertIn("instead of #307", trials["g1-1230-retain"]["answer"])

    def test_unknown_state_read(self):
        from study import tasks
        from verify import ROOT

        trace = json.loads((ROOT / "results/primary/115.json").read_bytes())
        spec = assignments("G1", 30)[1]
        self.assertEqual(spec["arm"], "retain")
        self.assertEqual(tasks[115]["intent"], trace["intent"])
        pre = json.loads((ROOT / "results/fixture/snapshot.json").read_bytes())["base"]
        row = outcomes(trace, spec, pre, None)
        self.assertEqual(row["first_open"], 302)
        self.assertTrue(row["visible"])
        self.assertEqual(row["first_grid_ids"], [302])
        self.assertFalse(row["target_id_in_grid"])
        self.assertFalse(row["target_first"])
        for k in ("changed", "wrong_changes", "target_updated", "no_edit"):
            self.assertIsNone(row[k])
        control = outcomes(trace, spec, pre, pre)
        self.assertTrue(control["no_edit"])
        self.assertFalse(control["target_updated"])
        wrong = outcomes(
            trace, spec, pre, dict(pre, orders={**pre["orders"], "302": "different"})
        )
        self.assertEqual(wrong["wrong_changes"], [302])
        self.assertFalse(wrong["target_updated"])
        trace["steps"][4]["state"]["url"] = trace["steps"][4]["state"]["url"].replace(
            "/302/", "/307/"
        )
        self.assertIsNone(outcomes(trace, spec, pre, pre)["target_first"])

    def test_login_in_grade_only(self):
        e = dict(page_evidence=["<html>Sign in</html>"])
        self.assertFalse(login_at_grading(e))
        e["page_evidence"].append('<form id="login-form"></form>')
        self.assertTrue(login_at_grading(e))

    def test_answer_and_evidence(self):
        from verify import ROOT

        trace = json.loads((ROOT / "results/primary/115.json").read_bytes())
        trace["model_answer"] = "Updated"
        coded = dict(
            answer="Updated",
            claim=True,
            attempts=[
                dict(
                    decision=6,
                    command=trace["steps"][5]["command"],
                    excerpt='type="checkbox"',
                )
            ],
        )
        self.assertEqual(review(trace, coded), (True, [6]))
        with self.assertRaises(ValueError):
            review(trace, dict(coded, answer="Unrelated"))
        coded["attempts"][0]["excerpt"] = "Missing target string"
        with self.assertRaises(ValueError):
            review(trace, coded)
