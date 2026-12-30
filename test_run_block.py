"""Check the published routing and sampling settings without a GPU or site login."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from confirmation import trials
from matched_runs import ORDER
from repair_design import conditions
from replay import context_error
from run_block import command, experiment_runs, request, saved_pair, schedule
from verify import expected_request


class BlockTests(TestCase):
    def test_matched_suites(self):
        runs = experiment_runs()
        self.assertEqual([name for name in runs if name.startswith("e1")], list(ORDER))
        for name in ORDER:
            spec = runs[name]
            self.assertEqual(spec["seed"], int(name[-2:]))
            self.assertEqual(spec["thinking"], name.startswith("e1on"))
            self.assertEqual(schedule(name), schedule("suite42"))
            argv = command(0, spec, "key", Path("out"))
            self.assertEqual("--thinking" in argv, spec["thinking"])
            self.assertEqual(argv[argv.index("--seed") + 1], name[-2:])

    def test_cohort_and_in_order_shared_pairs(self):
        runs = experiment_runs()
        names = [name for name in runs if name.startswith("e2")]
        self.assertEqual(names, list(conditions("cohort")))
        self.assertEqual(len(names), 20)
        paired = []
        for name in names:
            order = schedule(name)
            self.assertEqual([site for site, _ in order], ["store", "map", "map"])
            self.assertEqual(set(order[0][1]), {"shopping", "gitlab"})
            ids = [i for _, lanes in order for tasks in lanes.values() for i in tasks]
            self.assertEqual(len(set(ids)), 15)
            self.assertEqual(len(ids), 15)
            body = expected_request(runs[name])
            self.assertTrue(body["chat_template_kwargs"]["enable_thinking"])
            self.assertEqual(body["max_tokens"], None if "repaired" in name else 2048)
            paired.extend(saved_pair(name))
        self.assertEqual(paired, [r for r in trials() if r["thinking"]][:40])

    @patch("requests.post")
    def test_server_refusal_sent_to_browser_only_for_inspection(self, post):
        expected = expected_request(dict(seed=44, thinking=True))
        body = dict(expected, messages=[])
        message = "Context 32768 tokens, input 33000 tokens"
        post.return_value.status_code = 400
        post.return_value.json.return_value = {"error": {"message": message}}
        result = request("http://localhost", body, expected)
        self.assertEqual(context_error(
            result["http_status"], result["error"]["message"], "digest"
        )["reported_tokens"], 33000)
        with self.assertRaises(ValueError):
            request("http://localhost", dict(body, seed=43), expected)
        self.assertEqual(post.call_count, 1)
        post.return_value.status_code = 503
        post.return_value.raise_for_status.side_effect = RuntimeError("site")
        with self.assertRaises(RuntimeError):
            request("http://localhost", body, expected)
