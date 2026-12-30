import unittest

from comparison_cases import graph, sidebar


class ComparisonCases(unittest.TestCase):
    def test_chart_matches_project_and_visible_count(self):
        step = dict(
            state=dict(
                url="http://localhost/demo/repo/-/graphs/main",
                html="<div>repo</div> Contributors <span>Someone 12 commits</span>",
            ),
            messages_sha256="example",
            command='exit(message="Someone with 12 commits")',
        )
        episode = dict(steps=[step], score=1)
        self.assertEqual(graph(episode)["observed_commits"], 12)
        step["command"] = 'exit(message="Someone with 9 commits")'
        with self.assertRaises(ValueError):
            graph(episode)

    def test_sidebar_uses_the_scored_value_separately_from_previous_views(self):
        e = dict(
            steps=[
                dict(state=dict(html="Search Results Hall")),
                dict(state=dict(html="Sorry, way #123 could not be found.")),
            ],
            final_state=dict(url="http://localhost/search?q=Hall"),
            page_evidence=["Search Results\nHall"],
            stop="Reach max steps 2",
            score=1,
        )
        case = sidebar(e, "Hall")
        self.assertEqual(case["decisions_with_search_result"], [1])
        self.assertEqual(case["decisions_with_missing_way"], [2])
        self.assertTrue(case["contains_name"])
        e.update(page_evidence=["Missing"], score=0)
        self.assertFalse(sidebar(e, "Hall")["contains_name"])
