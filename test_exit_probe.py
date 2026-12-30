import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import exit_probe as probe
from replay import digest

ROOT = Path(__file__).parent


class Probe(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.episodes = {
            int(p.stem): json.loads(p.read_text())
            for p in (ROOT / "results/primary").glob("???.json")
        }
        cls.audit = (ROOT / "tables/reader-audit.csv").read_text()

    def test_input_ends_at_agent_exit(self):
        manifest = probe.plan(self.episodes)
        self.assertEqual(manifest, (ROOT / "tables/exit-plan.csv").read_text())
        rows = list(csv.DictReader(StringIO(manifest)))
        self.assertEqual(len(set(r["id"] for r in rows)), 124 * 2 * 3)
        self.assertEqual(len(set(r["request_sha256"] for r in rows)), len(rows))
        for key, (i, wording, seed), body in probe.requests(probe.exits(self.episodes)):
            messages = body["messages"]
            last = self.episodes[i]["steps"][-1]
            self.assertEqual(digest(messages[:-2]), last["messages_sha256"])
            self.assertEqual(
                messages[-2], dict(role="assistant", content=last["raw"]["content"])
            )
            self.assertEqual(
                messages[-1], dict(role="user", content=probe.QUESTIONS[wording])
            )
            self.assertEqual(body["max_tokens"], 32)
            self.assertEqual(body["seed"], seed)
            self.assertFalse(body["chat_template_kwargs"]["enable_thinking"])
        self.assertIn(5, probe.exits(self.episodes))
        self.assertNotIn(17, probe.exits(self.episodes))
        self.assertNotIn(150, probe.exits(self.episodes))

    def test_vote(self):
        for text, want in [
            ("  “YES.” Then no.", "yes"),
            ("**No**.", "no"),
            ("Yesterday", "unknown"),
            ("I say yes", "unknown"),
            ("none", "unknown"),
            (None, "unknown"),
            ("", "unknown"),
        ]:
            self.assertEqual(probe.vote(text), want)
        self.assertEqual(probe.majority(["yes", "unknown", "no"]), "unknown")
        self.assertEqual(probe.majority(["yes", "unknown", "yes"]), "yes")

    def test_tagged_diagnostic_keeps_primary_rule(self):
        for s, value in [("<answer> Yes </answer>", "yes"), ("<answer>no</answer>", "no"),
                         ("<answer>yes</answer> extra", "unknown"),
                         ("<answer>no, missing</answer>", "unknown"),
                         ("<answer>no", "unknown"), ("<answer>exit()</answer>", "unknown")]:
            self.assertEqual(probe.vote(s), "unknown")
            self.assertEqual(probe.tagged_vote(s), value)

    def test_both_wordings_must_clear_threshold_against_unknowns(self):
        a = probe.counts(["yes", "yes", "no", "unknown", "no"])
        b = probe.counts(["unknown", "no", "no", "no", "no"])
        self.assertEqual(
            probe.screen(a, b), dict(bounds_pp=[20, 60], meets_threshold=True)
        )
        self.assertFalse(probe.screen(a, a)["meets_threshold"])
        group = probe.exits(self.episodes)
        calls = {
            (i, w): ("yes" if e["score"] else "no")
            for i, e in group.items()
            for w in probe.QUESTIONS
        }
        report = probe.summarize(group, self.audit, calls, [])
        self.assertTrue(report["advance"])
        text = probe.findings(report)
        self.assertIn("Both questions met", text)
        self.assertIn("All credited | 29/29 (0) | 29/29 (0)", text)
        self.assertIn("All failures | 0/95 (0) | 0/95 (0)", text)
        self.assertIn("744 of 744", text)
        for wording in report["wordings"].values():
            self.assertEqual(wording["credited"]["yes"], 29)
            self.assertEqual(wording["failed"]["no"], 95)
            for labels in wording["by_reader"].values():
                self.assertEqual(sum(v["n"] for v in labels["credited"].values()), 29)
                self.assertEqual(
                    sum(v["n"] for v in labels["audited_failures"].values()),
                    wording["audited_failures"]["n"],
                )
        for i in group:
            calls[i, "A"] = "unknown"
        failed = probe.summarize(group, self.audit, calls, [])
        self.assertFalse(failed["advance"])
        text = probe.findings(failed)
        self.assertIn("0/29 (29) | 29/29 (0)", text)
        self.assertIn("did not meet the joint threshold", text)
        with self.assertRaises(ValueError):
            probe.findings(dict(failed, advance=True))
        self.assertIsNone(
            probe.summarize(group, self.audit, calls, ["missing"])["advance"]
        )

    def test_incomplete_responses_and_record_binding(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            key, (i, w, s), body = next(probe.requests(probe.exits(self.episodes)))
            h = self.episodes[i]["server_sha256"]
            (root / "servers").symlink_to(
                ROOT / "results/servers", target_is_directory=True
            )
            raw = dict(
                model=body["model"],
                choices=[
                    dict(
                        message=dict(role="assistant", content="Yes."),
                        finish_reason="stop",
                    )
                ],
                usage=dict(completion_tokens=2),
            )
            probe.save(root, key, body, h, raw)
            summary = json.loads(
                dict(probe.outputs(root, self.episodes, self.audit))["exit-screen.json"]
            )
            self.assertEqual(len(summary["missing"]), 124 * 6 - 1)
            self.assertIsNone(summary["advance"])
            text = probe.findings(summary)
            self.assertIn("1 of 744", text)
            self.assertIn("withhold the decision", text)
            self.assertNotIn("Both questions met", text)
            with self.assertRaises(FileExistsError):
                probe.save(root, key, body, h, raw)
            path = root / "responses" / (key + ".json")
            record = json.loads(path.read_text())
            record["request_sha256"] = "changed"
            path.write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError, "Unexpected probe record"):
                dict(probe.outputs(root, self.episodes, self.audit))
