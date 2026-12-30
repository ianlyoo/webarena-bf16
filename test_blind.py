import json
import unittest
from blind import sample, packet


class Blind(unittest.TestCase):
    def test_frozen_verdicts_and_resolution(self):
        from verify import audit

        primary = {
            i: dict(group="rules", score=i % 2, judge_messages=[]) for i in range(20)
        }
        votes = [
            dict(task_id=i, score=i % 2, reason="Shown on the final page.")
            for i in primary
        ]
        votes[7]["score"] = 0
        reading = dict(reader="Independent test reader", votes=votes)
        case = dict(
            run="primary",
            task_id=7,
            score=0,
            reason="The name matches but the location is wrong.",
        )
        runs = dict(primary=primary)
        report = audit(runs, reading, [case])
        self.assertEqual(report["agreements"], 19)
        self.assertEqual(report["disagreement_ids"], [7])
        self.assertEqual(report["sample_successes"], 10)
        self.assertEqual(report["reader_successes"], 9)
        self.assertEqual(report["resolved_sample_successes"], 9)
        self.assertEqual(primary[7]["score"], 1)
        for resolutions in ([], [case, case], [dict(case, reason="")]):
            with self.assertRaises(ValueError):
                audit(runs, reading, resolutions)
        for bad in (
            votes[:-1],
            votes + [votes[0]],
            [dict(votes[0], score=2)] + votes[1:],
        ):
            with self.assertRaises(ValueError):
                audit(runs, dict(reading, votes=bad), [case])

    def test_balance_and_reproducibility(self):
        episodes = {
            i: dict(group=("rules", "answer", "page")[i % 3], score=i % 2)
            for i in range(45)
        }
        chosen = sample(episodes)
        self.assertEqual(len(set(chosen)), 20)
        self.assertEqual(chosen, sample(dict(reversed(episodes.items()))))
        self.assertEqual(
            [
                sum(episodes[i]["group"] == g for i in chosen)
                for g in ("rules", "answer", "page")
            ],
            [10, 8, 2],
        )
        for e in episodes.values():
            e["score"] = 0
        with self.assertRaises(ValueError):
            sample(episodes)
        only_success = next(i for i in episodes if i not in chosen)
        episodes[only_success]["score"] = 1
        self.assertIn(only_success, sample(episodes))

    def test_no_verdict_in_packet(self):
        e = dict(
            task_id=0,
            intent="Find a button",
            steps=[dict(state={}, command="exit()", raw="hidden")],
            final_state={},
            page_evidence=[],
            stop="exit",
            score=1,
            rule_factor=1,
            judge_messages=["hidden"],
            judge={"response": "hidden"},
            settings={"model": "hidden"},
        )
        result = json.dumps(packet(e, {}))
        for key in ("hidden", "score", "rule_factor", "judge", "settings"):
            self.assertNotIn(key, result)
