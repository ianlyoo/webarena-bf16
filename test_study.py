import unittest
from study import tasks, group, parse, prompt


def parser_step(text):
    action, command, err = parse(prompt(), text)
    return dict(
        raw=dict(content=text),
        action=action["action_type"].name,
        element=action["element_id"],
        command=command,
        parse_error=err,
        state=dict(html="same"),
    )


class Release(unittest.TestCase):
    def test_comment_receipt_requires_correlated_changes(self):
        from bs4 import BeautifulSoup
        from forum_state import post_click

        before = dict(
            url="http://localhost:8080/f/example/8/title/comment/2",
            html='<strong data-text="1 comment"></strong><form>'
            '<textarea data-value="text"></textarea><button>Post</button></form>',
        )
        button = BeautifulSoup(before["html"], "html.parser").button

        def observed(path="8/title/comment/3", count=2, body="<p>text</p>"):
            after = dict(
                url="http://localhost:8080/f/example/" + path,
                html=f'<strong data-text="{count} comments"></strong><article>{body}</article>',
            )
            return post_click(before, after, button)["observed_comment_id"]

        self.assertEqual(observed(), 3)
        self.assertIsNone(observed(path="8/title/comment/2"))
        self.assertIsNone(observed(path="9/title/comment/3"))
        self.assertIsNone(observed(count=1))
        self.assertIsNone(observed(body="<form><p>text</p></form>"))
        self.assertIsNone(observed(body="<p>different</p>"))

    def test_internal_post_document(self):
        import json
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from playwright.sync_api import Page
        from study import create_stop_action, evaluate, helper_functions

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(
                helper_functions, "generate_from_openai_chat_completion", create=True
            ),
        ):
            path = Path(tmp) / "task.json"
            for i in range(135, 141):
                with self.subTest(task=i):
                    path.write_text(json.dumps(tasks[i]))
                    page = Mock(spec=Page)
                    page.url = "chrome-error://chromewebdata/"
                    page.evaluate.side_effect = RuntimeError("missing element")
                    result = evaluate(
                        SimpleNamespace(page=page),
                        [create_stop_action("fixture")],
                        path,
                    )
                    page.goto.assert_not_called()
                    self.assertEqual(
                        result["page_evidence"],
                        [""] * len(tasks[i]["eval"]["program_html"]),
                    )
                    self.assertEqual(result["rule_factor"], 0)
                    self.assertEqual(
                        len(result["judge_messages"]), int(group(tasks[i]) == "page")
                    )
                    self.assertEqual(json.loads(path.read_text()), tasks[i])

    def test_transient_fields_in_grading_pages(self):
        from release_pages import redact, check_pages

        page = """Visible label
          <meta content="private-a" name="csrf-token">
          <a href="/account/sign_out">Leave</a>
          <script>FORM_KEY = "private-b"
          const headers = {"X-CSRF-Token":"private-c","requestJWT":"private-d"}
          </script>"""
        rule = {"must_include": ["Visible |OR| missing", "absent"]}
        safe, receipt = redact(page, rule, False)
        self.assertNotIn("private-", safe)
        self.assertEqual(sum(receipt["fields"].values()), 5)
        self.assertEqual(receipt["inclusions_after"], [True, False])
        self.assertEqual(redact(safe, rule, False), (safe, None))
        with self.assertRaisesRegex(ValueError, "required match"):
            redact(page, {"must_include": ["private-b"]}, False)
        with self.assertRaisesRegex(ValueError, "separate review"):
            redact(page, rule, True)
        with self.assertRaisesRegex(ValueError, "Unredacted"):
            check_pages(dict(task_id=103, page_evidence=[page], judge_messages=[]))

    def test_cart_lines_exclude_suggestions(self):
        from order_state import cart_lines

        page = """
        <div class="product-item-name">Suggested</div>
        <div class="cart item">
          <strong class="product-item-name">Selected</strong>
          <span class="col price">$2.30</span>
          <div class="col qty"><input class="qty" value="2"></div>
          <span class="col subtotal">$4.60</span>
        </div>
        """
        self.assertEqual(
            cart_lines(page),
            [dict(product="Selected", price="$2.30", quantity=2, subtotal="$4.60")],
        )
        with self.assertRaises(ValueError):
            cart_lines(page.replace('class="qty"', 'class="unknown"'))

    def test_all_page_rubrics_accept_saved_content(self):
        import json
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        from answer_replay import offline_config
        from study import create_stop_action, evaluate, helper_functions

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(
                helper_functions, "generate_from_openai_chat_completion", create=True
            ),
        ):
            path = Path(tmp) / "task.json"
            for i, task in tasks.items():
                targets = task["eval"].get("program_html")
                if not targets:
                    continue
                with self.subTest(task=i):
                    path.write_text(json.dumps(offline_config(task)))
                    page = helper_functions.PseudoPage(
                        SimpleNamespace(content=lambda: "fixture"), task["start_url"]
                    )
                    result = evaluate(
                        SimpleNamespace(page=page),
                        [create_stop_action("fixture")],
                        path,
                    )
                    self.assertEqual(
                        result["page_evidence"], ["fixture"] * len(targets)
                    )

    def test_page_literal_normalization(self):
        import json
        from study import raw
        from answer_replay import state_replay

        source = {t["task_id"]: t for t in json.loads(raw)}
        self.assertEqual([i for i in source if source[i] != tasks[i]], [96])
        rule = source[96]["eval"]["program_html"][0]["required_contents"]
        self.assertEqual(rule["must_include"], "Good idea")
        rule["must_include"] = [rule["must_include"]]
        self.assertEqual(source, tasks)
        for text, expected in [("Good idea", 1), ("Good", 0), ("", 0)]:
            episode = dict(
                steps=[parser_step('<answer>exit(message="done")</answer>')],
                stop="exit",
                final_state={"url": "about:blank"},
                page_evidence=[text],
                judge_messages=[],
                rule_factor=expected,
            )
            self.assertEqual(state_replay({96: episode})["eligible"], 1)

    def test_state_replay_checks_page_values_and_url(self):
        from answer_replay import state_replay

        url = tasks[9]["eval"]["reference_url"].split(" |OR| ")[0]
        by_url = dict(
            final_state={"url": url},
            stop="exit",
            steps=[parser_step('<answer>exit(message="done")</answer>')],
            rule_factor=1,
            page_evidence=[],
            judge_messages=[],
        )
        by_page = dict(by_url, page_evidence=["jaw bruxism mouth guard"])
        report = state_replay({9: by_url, 29: by_page})
        self.assertEqual(report["eligible"], 2)
        self.assertEqual([r["selected_values"] for r in report["tasks"]], [0, 1])
        with self.assertRaisesRegex(ValueError, "rule_factor"):
            state_replay({9: dict(by_url, final_state={"url": "about:blank"})})
        with self.assertRaisesRegex(ValueError, "rule_factor"):
            state_replay({29: dict(by_page, page_evidence=["jaw"])})
        with self.assertRaisesRegex(ValueError, "Missing page evidence"):
            state_replay({29: dict(by_page, page_evidence=[])})
        with self.assertRaisesRegex(ValueError, "page_evidence"):
            state_replay(
                {29: dict(by_page, page_evidence=by_page["page_evidence"] * 2)}
            )
        with self.assertRaisesRegex(ValueError, "judge_messages"):
            state_replay({29: dict(by_page, judge_messages=[[]])})

    def test_wait_is_advertised_but_rejected(self):
        from answer_replay import parser_report

        wait = parser_step('<answer> do(action="Wait") </answer>')
        wrong = parser_step('<answer> do(action="Exit", message="done") </answer>')
        done = parser_step('<answer> exit(message="done") </answer>')
        report = parser_report(
            {1: dict(steps=[wait, wrong, done], stop="exit", score=0)}
        )
        self.assertEqual(report["rejected"], 2)
        self.assertEqual(report["rejected_literal_wait"], 1)
        self.assertEqual(report["wait_then_identical_html"], 1)
        self.assertEqual(report["other_rejections"], 1)
        wait["parse_error"] = None
        with self.assertRaisesRegex(ValueError, "Action replay differs"):
            parser_report({1: dict(steps=[wait, done], stop="exit", score=0)})

    def test_exit_syntax_replay_preserves_the_actual_termination(self):
        from answer_replay import parser_report

        incomplete = parser_step('<answer> exit(message="done" </answer>')
        broken = parser_step('<answer> exit(message="unfinished </answer>')
        done = parser_step('<answer> exit(message="done") </answer>')
        incomplete["finish"] = "stop"
        broken["finish"] = "length"
        report = parser_report(
            {1: dict(steps=[incomplete, broken, done], stop="exit", score=0)}
        )
        rows = report["rejected_exit_replay"]
        self.assertEqual(
            [r["accepted_with_closing_parenthesis"] for r in rows], [True, False]
        )
        self.assertEqual(report["rejected"], 2)
        self.assertEqual(report["decisions"], 3)
        self.assertEqual(incomplete["action"], "NONE")
        self.assertEqual(incomplete["command"], 'exit(message="done"')

    def test_repetition_spacing_replay(self):
        from answer_replay import parser_report

        plain = parser_step('<answer>do(action="Click", element="24")</answer>')
        spaced = parser_step('<answer>do(action="Click", element="24") </answer>')
        done = parser_step('<answer>exit(message="done")</answer>')
        steps = [plain, spaced, plain, spaced, plain, done]
        run = {9: dict(steps=steps, stop="exit", score=1)}
        report = parser_report(run)
        self.assertEqual(report["spacing_pass_ids"], [9])
        self.assertEqual(report["spacing_checks"][0]["spaces"], [0, 1, 0, 1, 0])
        self.assertEqual(report["spacing_checks"][0]["later_decisions"], 1)
        steps[1] = dict(spaced, state=dict(html="changed"))
        self.assertEqual(parser_report(run)["spacing_checks"], [])

    def test_cap_masks_other_released_stops(self):
        from answer_replay import parser_report

        clicks = [
            parser_step(f'<answer>do(action="Click", element="{i}")</answer>')
            for i in range(30)
        ]
        wait = parser_step('<answer>do(action="Wait")</answer>')
        done = parser_step('<answer>exit(message="done")</answer>')
        cap = "Reach max steps 30"
        report = parser_report(
            {
                1: dict(steps=clicks, stop=cap, score=0),
                2: dict(steps=clicks[:25] + [wait] * 5, stop=cap, score=0),
                3: dict(steps=clicks[:25] + [clicks[-1]] * 5, stop=cap, score=0),
                4: dict(steps=clicks, stop=cap, score=1),
                5: dict(steps=clicks[:29] + [done], stop="exit", score=0),
            }
        )
        self.assertEqual(report["stops"][cap]["fail_ids"], [1, 2, 3])
        self.assertEqual(report["stops"]["exit"]["fail_ids"], [5])
        self.assertEqual(report["can_continue_ids"], [1, 4])
        self.assertEqual(report["can_continue_failed_ids"], [1])
        self.assertEqual(
            [r["stop_with_cap_31"] for r in report["cap_replay"]],
            [
                None,
                "Failed to parse actions for 5 times",
                "Same action for 5 times",
                None,
            ],
        )

    def test_diagnostic_is_scored_only_in_the_original(self):
        from answer_replay import answer_replay

        def record(command, count, reason):
            text = f"<answer>{command}</answer>"
            action, parsed, error = parse(prompt(), text)
            step = dict(
                raw={"content": text},
                action=action["action_type"].name,
                command=parsed,
                parse_error=error,
                element=action["element_id"],
            )
            return dict(
                steps=[step] * count,
                intent=tasks[17]["intent"],
                stop=reason,
                rule_factor=1,
                score=1,
            )

        repeated = record(
            'do(action="Click", element="24")', 5, "Same action for 5 times"
        )
        explicit = record('exit(message="5")', 1, "exit")
        result = answer_replay({17: repeated})
        self.assertEqual(result["forced_ids"], [17])
        self.assertEqual(result["changed_ids"], [17])
        self.assertEqual(result["tasks"][0]["blank_diagnostic_score"], 0)
        self.assertEqual(repeated["score"], 1)
        result = answer_replay({17: explicit})
        self.assertEqual(result["forced_ids"], [])
        self.assertEqual(result["tasks"][0]["blank_diagnostic_score"], 1)
        repeated["score"] = 0
        with self.assertRaisesRegex(ValueError, "String replay disagrees"):
            answer_replay({17: repeated})

    def test_word_boundaries_use_the_original_grade(self):
        from answer_replay import word_boundaries

        def row(i, answer, grade):
            return dict(
                task_id=i, scorer_input=answer, released_score=grade,
                reference=tasks[i]["eval"]["reference_answers"], stop="exit",
            )

        rows = [
            row(15, "The zip code is 15232. There is another location.", 0),
            row(32, "The leading brand is 'hollister' here.", 0),
            row(17, "There were 15 reviews.", 0),
            row(21, "The total was 39.64.", 1),
        ]
        result = word_boundaries(rows)
        self.assertEqual(result["eligible_ids"], [15, 32, 17, 21])
        self.assertEqual(result["whole_word_ids"], [15, 32, 21])
        period, quoted = result["failed_matches"]
        self.assertEqual(period["variants"]["recorded"]["tokens"], ["15232."])
        self.assertEqual(period["variants"]["space_right"]["score"], 1)
        edits = quoted["variants"]
        self.assertEqual(edits["recorded"]["tokens"], ["'hollister"])
        self.assertEqual(edits["recorded"]["score"], 0)
        self.assertEqual(edits["reference_case"]["score"], 0)
        self.assertEqual(edits["drop_left"]["score"], 1)
        self.assertEqual(edits["drop_right"]["score"], 0)
        self.assertEqual(edits["drop_both"]["score"], 1)
        self.assertEqual(rows[1]["released_score"], 0)
        self.assertIn("'hollister'", rows[1]["scorer_input"])

    def test_scroll_fixture(self):
        import json
        from check_terms import inspect, RECORD

        trace = json.loads(RECORD.read_text())
        self.assertEqual(trace["intent"], tasks[8]["intent"])
        cues = inspect(trace)
        self.assertEqual(cues["nike"], [2, 3, 4])
        self.assertEqual(cues["Top Search Terms"], [2, 3])
        self.assertEqual(cues[tasks[8]["intent"]], [1, 2, 3, 4, 5])
        trace["received_sha256"].reverse()
        with self.assertRaises(ValueError):
            inspect(trace)

    def test_message_replay(self):
        from replay import digest, replay

        intent = tasks[8]["intent"]
        template = prompt()
        history = ["None"]
        steps = []
        for html, content in [
            ("old-only and café", "click café"),
            ("second", None),
            ("third", "done"),
        ]:
            sent = template.construct(
                [{"observation": {"text": html}}], intent, {"action_history": history}
            )
            steps.append(
                dict(
                    state=dict(html=html),
                    raw=dict(content=content, reasoning="private"),
                    messages_sha256=digest(sent),
                )
            )
            history.append(content or "")
        episode = dict(task_id=8, intent=intent, steps=steps)
        self.assertEqual(replay(episode, "old-only")[-1]["in_messages"], False)
        final = replay(episode, "café")[-1]
        self.assertEqual(final["prior_replies"], [1])
        self.assertFalse(final["current_html"])
        self.assertTrue(replay(episode, intent)[-1]["task"])
        self.assertFalse(replay(episode, "private")[-1]["in_messages"])
        steps[0]["raw"]["content"] = "different"
        with self.assertRaisesRegex(ValueError, "decision 2"):
            replay(episode)

    def test_task_index(self):
        from prepare import ROOT
        from task_index import index_csv
        from verify import task_index

        self.assertEqual(index_csv(), (ROOT / "task-index.csv").read_text())
        rows = task_index()
        self.assertEqual(
            [int(row["lite_id"]) for row in rows if "+" in row["sites"]],
            [23, 64, 102, 127, 144, 146, 147, 155, 158, 161],
        )
        self.assertEqual(rows[64]["start_site"], "Map")
        self.assertEqual(rows[144]["login_sites"], "reddit")
        self.assertEqual(rows[158]["login_sites"], "")

    def test_split(self):
        self.assertEqual(list(tasks), list(range(165)))
        self.assertEqual(
            [
                sum(group(t) == g for t in tasks.values())
                for g in ("rules", "answer", "page")
            ],
            [109, 50, 6],
        )
        self.assertEqual(tasks[0]["old_task_id"], 4)
        self.assertTrue(all(t["require_reset"] is False for t in tasks.values()))
        self.assertEqual(
            {
                i: len(t["start_url"].split(" |AND| "))
                for i, t in tasks.items()
                if " |AND| " in t["start_url"]
            },
            {103: 3},
        )

    def test_parser(self):
        action, command, error = parse(
            prompt(), '<answer>do(action="Click", element="7")</answer>'
        )
        self.assertEqual(action["element_id"], "7")
        self.assertEqual(command, 'do(action="Click", element="7")')
        self.assertFalse(error)
        self.assertTrue(parse(prompt(), 'do(action="Type")')[-1])
        self.assertTrue(parse(prompt(), '<answer>exit(message="N/A")')[-1])

    def test_prespecified_pairs(self):
        import json
        from collections import Counter
        from pathlib import Path

        design = json.loads(Path("design.json").read_text())
        pairs = design["paired_core"] + design["paired_extra"]
        self.assertEqual(len(set(pairs)), 18)
        self.assertFalse(set(pairs) & set(design["calibration_only"]))
        for key in ("paired_core", "paired_extra"):
            batch = [tasks[i] for i in design[key]]
            self.assertTrue(all(len(t["sites"]) == 1 for t in batch))
            counts = Counter((t["sites"][0], group(t)) for t in batch)
            self.assertEqual(set(counts.values()), {1})
            for site, _ in counts:
                self.assertEqual(counts[site, "rules"], counts[site, "answer"])

    def test_prompt_and_parser_differences(self):
        import csv
        import io
        from answer_replay import action_examples

        command = 'do(action="go_backward")'
        trace = {84: {"steps": [{"command": command}] * 5}}
        rows = list(csv.DictReader(io.StringIO(action_examples(trace))))
        documented = [r for r in rows if r["source"] == "documented form"]
        self.assertEqual(len(documented), 6)
        self.assertTrue(all(r["action"] == "NONE" and r["error"] for r in documented))
        examples = [r for r in rows if r["source"] == "prompt example"]
        self.assertEqual(len(examples), 7)
        self.assertEqual(
            [r["command"].split('"')[1] for r in examples if r["error"]], ["Search"]
        )
        by_command = {r["command"]: r for r in rows}
        self.assertEqual(by_command[command]["exact_count"], "5")
        self.assertEqual(by_command[command]["task_ids"], "84")
        self.assertEqual(by_command[command]["action"], "NONE")
        self.assertEqual(by_command["go_backward()"]["exact_count"], "0")
        self.assertEqual(by_command['do(action="Go Backward")']["action"], "GO_BACK")
        self.assertEqual(by_command['do(action="Go Forward")']["action"], "GO_FORWARD")

    def test_transition(self):
        from show_step import transition

        step = dict(
            state="a",
            raw={},
            command="go_backward()",
            action="NONE",
            parse_error="ActionParsingError",
            element="",
        )
        episode = dict(
            task_id=-1,
            intent="Test",
            steps=[step, dict(step, state="b")],
            final_state="c",
            score=0,
        )
        self.assertEqual(transition(episode, 1)["after"], "b")
        self.assertEqual(transition(episode, 2)["after"], "c")
        self.assertNotIn("score", transition(episode, 1))
        episode["steps"][1]["action"] = "STOP"
        self.assertIsNone(transition(episode, 2)["after"])
