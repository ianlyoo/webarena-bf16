import json
from datetime import timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from confirmation_records import CUTOFF, require_timely
from flip_audit import assess, changed_pairs
from matched_runs import analysis, audit_counts, grading_groups, submission_comments, usage


def toy_rows():
    for seed in (42, 43, 44):
        for i in range(165):
            for arm in ("on", "off"):
                yield {
                    "lite_id": i,
                    "arm": arm,
                    "site": "fixture",
                    "seed": seed,
                    "credit": int(i < 2 and arm == "on" or i == 2 and arm == "off"),
                    "steps": 2,
                    "stop": "exit" if i <= 2 else "context",
                    "prompt_tokens": 200,
                    "completion_tokens": 32,
                    "reasoning_tokens": 15 if arm == "on" else 0,
                    "wall_s": 8.0,
                    "rejected": int(i == 2),
                    "truncated": 0,
                    "execution_errors": 0,
                }


class MatchedTests(TestCase):
    def test_url_only_is_nested_and_mixed_rules_are_not_url_only(self):
        index = [
            dict(group="rules", evaluator="url_match"),
            dict(group="rules", evaluator="url_match+program_html"),
            dict(group="answer", evaluator="string_match"),
            dict(group="page", evaluator="program_html"),
        ]
        tasks = [dict(lite_id=i, off=i, on=3-i) for i in range(4)]
        rows = list(grading_groups(tasks, index))
        self.assertEqual(
            [(r["group"], r["episodes_per_mode"], r["off_passes"], r["on_passes"])
             for r in rows],
            [("rules", 6, 1, 5), ("semantic", 6, 5, 1), ("url_only", 3, 0, 3)],
        )

    def test_submission_comment_evidence(self):
        def event(index, confirmed=None, path="/f/x", body=True, error=False):
            return dict(
                decision=index, execution_error=error, path=path,
                post=dict(observed_comment_id=confirmed, matches_non_form_body=body,
                          next_path="/f/x/comment/3"),
            )

        case = dict(task_id=7, score=1, decisions=[
            event(1, 3), event(2, path="/search"), event(3, path="/f/x/comment/3/"),
            event(4, body=False), event(5, error=True), {"decision": 6},
        ])
        row = submission_comments(case, "on", 42)
        self.assertEqual(row["confirmed_after"], "1")
        self.assertEqual(row["body_and_url_only_after"], "2")
        self.assertEqual(row["credit"], 1)

    def test_box_match_is_not_an_id_lookup(self):
        from matched_runs import box_clicks

        box = '<td data-bbox="10,11,12,13">cell</td>'
        def click(html, **extra):
            step = dict(action="CLICK", element="10,11,12,13", parse_error="",
                        execution_error="missing", state=dict(html=html))
            return step | extra

        group = {7: dict(steps=[
            click(f"<tr>{box}</tr>"),
            click(f'<tr id="4">{box}<td id="3"></td></tr>'),
            click(box + '<span id="10,11,12,13"></span>'),
            click(box + box, execution_error=""),
            click(box, parse_error="invalid"),
            click(box, action="TYPE"),
            click(box, element="10,11,12,14"),
        ])}
        rows = list(box_clicks(group, "on", 44))
        self.assertEqual(
            [(r["decision"], r["box_matches"], r["ids_in_row"], r["execution_error"])
             for r in rows],
            [(1, 1, 0, 1), (2, 1, 2, 1), (4, 2, "", 0)],
        )

    def test_seen_comment_and_final_grade_can_diverge(self):
        from matched_runs import comment_row

        def click(n, path, observed, nested=False):
            return dict(decision=n, post=dict(
                observed_comment_id=observed, draft="???", next_path=path,
                reply_to_comment=nested,
            ))

        case = dict(task_id=141, required_path="/topic", final_path="/",
                    graded_value=[""], score=0, post_clicks=4, decisions=[
                        click(2, "/topic/comment/1", 1),
                        click(5, "/topic/comment/2", 2, True),
                        click(8, "/topic/comment/2", None),
                        click(9, "/topic2/comment/3", 3),
                    ])
        row = comment_row(case, "off", 43, "???")
        self.assertEqual(row["seen_after"], "2 5")
        self.assertEqual(row["nested_after"], "5")
        self.assertEqual((row["on_thread"], row["body_match"], row["credit"]), (0, 0, 0))
        case.update(final_path="/topic/comment/1", graded_value=["???"])
        row = comment_row(case, "off", 43, "other")
        self.assertEqual((row["on_thread"], row["body_match"], row["seen_after"]), (1, 0, ""))

    def test_collection_cutoff(self):
        local = CUTOFF.astimezone(timezone(timedelta(hours=9)))
        earlier = local - timedelta(seconds=1)
        late = local + timedelta(microseconds=1)
        require_timely(earlier, CUTOFF)
        require_timely(local)
        for reads in [(), (late,), (earlier, late), (late, earlier)]:
            with self.assertRaisesRegex(ValueError, "cutoff"):
                require_timely(*reads)

    def test_independent_votes_remain_separate_from_resolution(self):
        def suite(thinking):
            return {
                i: dict(
                    task_id=i,
                    settings=dict(seed=42, chat_template_kwargs=dict(enable_thinking=thinking)),
                    score=int(i == 0 and thinking),
                    intent="Find a value",
                    steps=[dict(command="exit(message='value')")],
                    final_state={},
                    stop="exit",
                    page_evidence=[],
                )
                for i in range(165)
            }

        off, on = suite(False), suite(True)
        cases = sorted(
            (r for r, _ in changed_pairs(off, on)), key=lambda r: r["case"]
        )
        self.assertEqual(len({r["case"] for r in cases}), 2)

        def vote(record, label):
            return dict(
                case=record["case"], task_id=0, label=label,
                score=int(label == "supported"), source="command", index=0,
                decision=1, excerpt="value", reason="Sample evidence",
            )

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "packets.json").write_text(json.dumps(cases))
            first = [vote(r, "supported") for r in cases]
            second = [vote(r, "uncertain" if r["arm"] == "on" else "supported") for r in cases]
            for name, votes in (("first", first), ("second", second)):
                (root / (name + ".json")).write_text(json.dumps(dict(votes=votes)))
            path = root / "resolutions.json"
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "disagreement"):
                list(assess(off, on, root))
            case = next(r for r in cases if r["arm"] == "on")
            path.write_text(json.dumps({case["case"]: vote(case, "supported")}))
            reviews = list(assess(off, on, root))
            changes = [dict(lite_id=0, seed=42, direction="gain")]
            gain, counterpart, loss, _ = list(audit_counts(changes, reviews))
            self.assertEqual(gain["both_supported"], 0)
            self.assertEqual(gain["disagreements"], 1)
            self.assertEqual(gain["settled_supported"], 1)
            self.assertEqual(counterpart["both_supported"], 1)
            self.assertEqual(loss["episodes"], 0)
            for altered in (reviews[:1], reviews * 2, [dict(r, credit=1) for r in reviews]):
                with self.assertRaisesRegex(ValueError, "both sides"):
                    list(audit_counts(changes, altered))

    def test_replicates_share_their_task(self):
        result = analysis(list(toy_rows()))
        effect = result["effects"][0]
        self.assertEqual(
            (effect["gains"], effect["losses"], effect["ties"]), (2, 1, 162)
        )
        self.assertEqual(effect["delta"], 1 / 165)
        self.assertEqual(effect["p"], 1.0)
        self.assertEqual(len(result["changes"]), 9)
        self.assertEqual([r["lost"] for r in result["seeds"]], [1, 1, 1])
        self.assertEqual(result["tasks"][0]["gain_seeds"], "42 43 44")
        self.assertEqual(result["tasks"][2]["loss_seeds"], "42 43 44")
        self.assertEqual(result["effects"][1]["p"], "")

    def test_cost_denominators(self):
        rows = list(toy_rows())
        groups = usage(rows)
        self.assertEqual(groups[-1]["completion_tokens_per_pass"], 32 * 165 / 2)
        self.assertEqual(groups[-1]["failure_context"], 162 * 3)
        self.assertEqual(groups[-1]["rejected_failures"], 3)
        self.assertEqual(groups[0]["rejected_failures"], 0)
        for r in rows:
            r.update(credit=0, reasoning_tokens="")
        group = usage(rows)[-1]
        self.assertIsNone(group["wall_s_per_pass"])
        self.assertIsNone(group["reasoning_tokens"])
        self.assertEqual(group["wall_s_per_episode"], 8)

    def test_incomplete_or_duplicated_rows(self):
        rows = list(toy_rows())
        for altered in [rows[:-1], rows + rows[:1]]:
            with self.assertRaises(ValueError):
                analysis(altered)
