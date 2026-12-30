import copy
import unittest
from unittest.mock import patch

from judge import PRIMARY, SECONDARY, grade, record
from study import helper_functions
from verify import labels, sensitivity


class IndependentJudges(unittest.TestCase):
    def test_transport_failure_is_logged_without_a_vote(self):
        import requests
        from judge import api_transport, failure, votes
        from verify import call_date

        send = api_transport("secondary", "fixture")
        for error, reason in [
            (requests.ReadTimeout(), "timeout"),
            (requests.ConnectionError(), "connection_error"),
        ]:
            with patch("requests.post", side_effect=error):
                call = grade(self.messages, "secondary", send)
            self.assertEqual(call["failure"], reason)
            self.assertEqual(votes([call]), [])
            day = call_date(call)
            call["started_utc"] = None
            call["start_window_utc"] = [day + "T00:00:00Z", day + "T00:02:00Z"]
            self.assertEqual(call_date(call), day)
            call["response"] = "correct"
            with self.assertRaises(ValueError):
                failure(call, "secondary")

    def test_primary_refusals_and_substitutions_by_site(self):
        import csv
        import io

        from verify import primary_call_table

        e = {
            "task_id": 1,
            "group": "answer",
            "score": None,
            "rule_factor": 1,
            "judge_messages": [self.messages],
        }
        forum = dict(e, task_id=5)

        def respond(**changes):
            return grade(
                self.messages,
                "primary",
                lambda body: dict(self.primary(body), **changes),
            )

        # Even a syntactically valid positive label must not count on these calls.
        record(e, "primary", respond(stop_reason="refusal"))
        record(e, "primary", respond(model="substituted"))
        record(e, "primary", respond(model="substituted", stop_reason="refusal"))
        self.assertIsNone(e["score"])
        for _ in range(3):
            record(
                e, "primary", respond(content=[{"type": "text", "text": "incorrect"}])
            )
        self.assertEqual(e["score"], 0)
        record(forum, "primary", respond())
        rows = {
            r["site"]: r
            for r in csv.DictReader(io.StringIO(primary_call_table([e, forum])))
        }
        self.assertEqual(rows["Map"]["refusals"], "2")
        self.assertEqual(rows["Map"]["model_mismatches"], "2")
        self.assertEqual(rows["Map"]["refusal_or_mismatch"], "3")
        self.assertEqual(rows["Map"]["affected_ids"], "1")
        self.assertEqual(rows["Forum"]["invalid"], "0")
        self.assertEqual(rows["Forum"]["pending"], "1")
        self.assertEqual(rows["All"]["calls"], "7")
        self.assertEqual(rows["All"]["invalid"], "3")
        e["judges"]["primary"][0]["failure"] = None
        with self.assertRaises(ValueError):
            primary_call_table([e, forum])

    def setUp(self):
        with patch.object(
            helper_functions,
            "generate_from_openai_chat_completion",
            create=True,
            return_value="correct",
        ) as grader:
            helper_functions.llm_fuzzy_match(
                "The word is orchid.", "Orchid", "Which word appeared on the button?"
            )
            self.messages = grader.call_args.kwargs["messages"]

    def primary(self, payload):
        self.assertEqual(payload["system"], self.messages[0]["content"])
        self.assertEqual(payload["messages"], self.messages[1:])
        self.assertEqual(payload["model"], PRIMARY)
        self.assertNotIn("temperature", payload)
        self.assertEqual(payload["output_config"], {"effort": "low"})
        self.assertEqual(payload["thinking"], {"type": "adaptive"})
        return {
            "model": PRIMARY,
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 2},
            "content": [{"type": "text", "text": "correct\n"}],
        }

    def secondary(self, payload):
        self.assertEqual(
            payload["systemInstruction"]["parts"][0]["text"],
            self.messages[0]["content"],
        )
        self.assertEqual(
            payload["contents"][0]["parts"][0]["text"], self.messages[1]["content"]
        )
        self.assertEqual(payload["generationConfig"]["temperature"], 0)
        return {
            "modelVersion": SECONDARY,
            "usageMetadata": {"promptTokenCount": 120, "totalTokenCount": 125},
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": "incorrect"}]}}
            ],
        }

    def test_verdict_separation(self):
        episode = {
            "group": "answer",
            "task_id": 1,
            "judge_messages": [self.messages],
            "rule_factor": 1,
            "score": None,
        }
        secondary = grade(self.messages, "secondary", self.secondary)
        record(episode, "secondary", secondary)
        self.assertIsNone(episode["score"])
        with self.assertRaises(ValueError):
            labels(episode)
        primary = grade(self.messages, "primary", self.primary)
        record(episode, "primary", primary)
        self.assertIsNone(episode["score"])
        record(episode, "primary", copy.deepcopy(primary))
        self.assertIsNone(episode["score"])
        record(episode, "primary", copy.deepcopy(primary))
        self.assertEqual(episode["score"], 1)
        self.assertEqual(primary["response"], "correct\n")
        with self.assertRaises(ValueError):
            record(episode, "primary", primary)
        result = sensitivity(
            [
                episode,
                {"task_id": 4, "group": "rules", "score": 1, "judge_messages": []},
            ]
        )
        self.assertEqual(result["binary_disagreement_ids"], [1])
        self.assertEqual(result["combined_secondary_successes"], 1)
        self.assertEqual(result["called"], 1)
        self.assertEqual(result["secondary_loss_ids"], [1])
        self.assertEqual(result["secondary_gain_ids"], [])
        blocked = dict(episode, task_id=45, rule_factor=0, score=0)
        inverse = copy.deepcopy(episode)
        inverse.update(task_id=3, score=0)
        for call in inverse["judges"]["primary"]:
            call["response"] = "incorrect"
        inverse["judges"]["secondary"][0]["response"] = "correct"
        comparison = sensitivity([episode, blocked, inverse])
        self.assertEqual(comparison["binary_disagreement_ids"], [1, 45, 3])
        self.assertEqual(comparison["unchanged_due_to_rule_ids"], [45])
        self.assertEqual(comparison["secondary_loss_ids"], [1])
        self.assertEqual(comparison["secondary_gain_ids"], [3])
        self.assertEqual(comparison["primary_successes"], 1)
        self.assertEqual(comparison["secondary_successes"], 1)
        changed = copy.deepcopy(episode)
        changed["judges"]["primary"][0]["request"]["temperature"] = 1
        with self.assertRaises(ValueError):
            labels(changed)

    def test_missing_page_evidence(self):
        e = {
            "group": "page",
            "task_id": 109,
            "judge_messages": [],
            "rule_factor": 0,
            "score": 0,
        }
        with self.assertRaises(ValueError):
            sensitivity([e])
        with self.assertRaises(ValueError):
            labels(dict(e, group="answer"))

    def test_partial_credit_is_zero(self):
        e = {
            "group": "answer",
            "task_id": 1,
            "judge_messages": [self.messages],
            "rule_factor": 1,
            "score": None,
        }
        primary = grade(self.messages, "primary", self.primary)
        primary["response"] = "partially correct"
        for _ in range(3):
            record(e, "primary", copy.deepcopy(primary))
        record(e, "secondary", grade(self.messages, "secondary", self.secondary))
        counts = sensitivity([e])
        self.assertEqual(e["score"], 0)
        self.assertEqual(counts["exact_agreements"], 0)
        self.assertEqual(counts["binary_agreements"], 1)

    def test_every_semantic_rubric_requests_one_judgement(self):
        import json
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import Mock

        from playwright.sync_api import Page

        from study import create_stop_action, evaluate, group, tasks
        from answer_replay import replay_prompt

        seen = []
        page = Mock(spec=Page)
        page.evaluate.side_effect = ValueError("Fixture has no matching element")
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("evaluation_harness.evaluators.time.sleep"),
        ):
            path = Path(folder) / "task.json"
            for i, task in tasks.items():
                if group(task) == "rules":
                    continue
                with self.subTest(task_id=i):
                    page.url = task["start_url"]
                    path.write_text(json.dumps(task))
                    out = evaluate(
                        SimpleNamespace(page=page),
                        [create_stop_action("Fixture")],
                        path,
                    )
                    self.assertIsNone(out["score"])
                    self.assertEqual(len(out["judge_messages"]), 1)
                    if group(task) == "answer":
                        self.assertEqual(
                            out["judge_messages"][0],
                            replay_prompt(task, create_stop_action("Fixture")),
                        )
                    if group(task) == "page":
                        self.assertEqual(out["page_evidence"], [""])
                    seen.append(i)
        self.assertEqual(len(seen), 56)

    def test_failed_calls_do_not_vote_and_restart_resumes(self):
        import json
        import tempfile
        from pathlib import Path

        from judge import grade_folder

        e = {
            "group": "answer",
            "task_id": 1,
            "judge_messages": [self.messages],
            "rule_factor": 1,
            "score": None,
        }
        record(e, "secondary", grade(self.messages, "secondary", self.secondary))
        responses = iter(
            [
                ("max_tokens", "correct"),
                ("refusal", ""),
                ("end_turn", "incorrect"),
                ("end_turn", "unclear"),
                ("end_turn", "correct"),
                ("end_turn", "partially correct"),
            ]
        )

        def send(body):
            result = self.primary(body)
            stop, text = next(responses)
            result["stop_reason"] = stop
            result["content"][0]["text"] = text
            return result

        with (
            tempfile.TemporaryDirectory() as temp,
            patch("judge.time.sleep"),
            patch("builtins.print"),
        ):
            folder = Path(temp)
            path = folder / "001.json"
            path.write_text(json.dumps(e))
            with self.assertRaises(RuntimeError):
                grade_folder(folder, "primary", send)
            self.assertIsNone(json.loads(path.read_text())["score"])
            grade_folder(folder, "primary", send)
            grade_folder(folder, "primary", send)
            e = json.loads(path.read_text())
        self.assertEqual(e["score"], 0)
        stats = sensitivity([e])
        self.assertEqual(stats["failed_calls"]["primary"], 3)
        self.assertEqual(stats["no_exact_majority_ids"], [1])
        self.assertEqual(stats["exact_comparable"], 0)
        self.assertEqual(stats["binary_agreements"], 1)
        self.assertEqual(stats["primary_binary_unanimous"], 0)
        from verify import audit

        run = {
            i: dict(group="rules", score=i % 2, judge_messages=[]) for i in range(20)
        }
        run[1] = e
        votes = [
            dict(task_id=i, score=case["score"], reason="Fixture")
            for i, case in run.items()
        ]
        reading = dict(reader="Independent test reader", votes=votes)
        with self.assertRaisesRegex(ValueError, "disagreement"):
            audit({"primary": run}, reading, [])
        resolved = dict(
            run="primary", task_id=1, score=0, reason="Missing requested attribute"
        )
        report = audit({"primary": run}, reading, [resolved])
        self.assertEqual(report["agreements"], 20)
        self.assertEqual(report["resolution_ids"]["primary"], [1])
