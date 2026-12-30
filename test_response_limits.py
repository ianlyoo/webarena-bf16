"""Separate the reference generation limit from the patched context budget."""
from unittest import TestCase

from server_record import LENGTH
from verify import check_usage, expected_request


class ResponseLimits(TestCase):
    def test_only_the_repaired_arm_uses_the_remaining_context(self):
        for seed in (42, 43, 44, 3101):
            reference = dict(seed=seed, thinking=True)
            original = expected_request(reference)
            self.assertEqual(original["max_tokens"], 2048)
            self.assertEqual(
                expected_request(dict(reference, repaired=True)),
                dict(original, max_tokens=None),
            )
            self.assertEqual(
                expected_request(dict(reference, thinking=False))["max_tokens"], 2048
            )
        for overrides in ({"thinking": False}, {"greedy": True}, {"repaired": 1}):
            condition = dict(seed=42, thinking=True, repaired=True)
            condition.update(overrides)
            with self.assertRaises(ValueError):
                expected_request(condition)

    def test_context_never_exceeded(self):
        def usage(prompt, output):
            return dict(
                prompt_tokens=prompt,
                completion_tokens=output,
                total_tokens=prompt + output,
            )

        check_usage(usage(10, 2048), 2048)
        check_usage(usage(10, LENGTH - 10), None)
        for row, budget in [
            (usage(10, 2049), 2048),
            (usage(10, LENGTH - 9), None),
            (usage(LENGTH, 1), 2048),
            (usage(10, -1), None),
            (usage(0, 1), None),
        ]:
            with self.assertRaises(ValueError):
                check_usage(row, budget)
