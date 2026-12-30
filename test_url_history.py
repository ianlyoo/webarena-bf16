from unittest import TestCase

from study import tasks
from url_history import observations, summary


class UrlTests(TestCase):
    def test_url_only(self):
        target = tasks[9]["eval"]["reference_url"]
        other = "about:blank"
        def step(url):
            return dict(state=dict(url=url), parse_error=None)

        cases = {
            9: dict(steps=[step(other), step(target), step(target)], stop="exit",
                    final_state={"url": other}, score=0),
            44: {},  # Includes a URL criterion but also requires an answer.
        }
        (row,) = observations(cases, "on", 42)
        self.assertEqual(row["matched_after"], "1 2")
        self.assertEqual(row["lost_by_end"], 1)
        self.assertEqual(row["decisions_after_first"], 2)
        cases[9]["score"] = 1
        with self.assertRaisesRegex(ValueError, "grade"):
            list(observations(cases, "on", 42))
        cases[9]["final_state"]["url"] = target
        cases[9]["steps"] = [step(other)]
        (row,) = observations(cases, "on", 42)
        self.assertEqual(row["first_match_after"], 1)
        self.assertEqual(row["decisions_after_first"], 0)
        cases[9]["steps"] = [step(target)]
        (row,) = observations(cases, "on", 42)
        self.assertEqual(list(summary([row]))[0]["initial_matches"], 1)
