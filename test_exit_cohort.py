from collections import Counter
from unittest import TestCase
from exit_cohort import allocation, literal_exit


class ExitCohortTests(TestCase):
    def test_single_edit_only(self):
        for text in [
            "exit()",
            "exit(",
            'exit(message="answer")',
            'exit(message="answer',
            'exit(message="first\nsecond"',
            'exit(message="answer",',
            'exit(message="answer", extra="value"',
            'exit(other="answer"',
            'exit(message=f"{answer}"',
            'exit(message=x + "answer"',
            'do(action="wait"',
            None,
        ]:
            with self.subTest(text=text):
                self.assertIsNone(literal_exit(text))

    def test_recovers_the_message(self):
        self.assertEqual(literal_exit('exit(message="answer"'), "answer")
        self.assertEqual(literal_exit('exit("answer"'), "answer")
        self.assertEqual(literal_exit("exit(message=''"), "")
        self.assertEqual(literal_exit('exit(message="first\\nsecond"'), "first\nsecond")

    def test_balanced_pairs(self):
        schedule = list(allocation())
        self.assertEqual(len(schedule), 20)
        for i in range(10):
            pair = schedule[2*i:2*i+2]
            self.assertEqual([x["position"] for x in pair], [1, 2])
            self.assertEqual({x["seed"] for x in pair}, {3101+i})
            self.assertEqual({x["arm"] for x in pair}, {"shipped", "repaired"})
        self.assertEqual(
            Counter(x["arm"] for x in schedule[::2]), {"shipped": 5, "repaired": 5}
        )
