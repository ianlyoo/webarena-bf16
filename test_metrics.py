import unittest

from verify import metrics


class Metrics(unittest.TestCase):
    def test_replay_coverage_counts_each_task_once(self):
        from verify import replay_coverage

        def report(*ids):
            return dict(eligible=len(ids), tasks=[dict(task_id=i) for i in ids])

        run = {44: {}, 45: {}, 8: {}}
        result = replay_coverage(run, report(44, 45), report(8), report(44, 45))
        self.assertEqual(result["unique"], 3)
        self.assertEqual(result["both"], [44, 45])
        for items in [report(44), report(44, 44), report(44, 45, 45)]:
            with self.assertRaisesRegex(ValueError, "coverage"):
                replay_coverage(run, items, report(8), report(44, 45))

    def test_figure_counts_passes_without_requiring_an_exit(self):
        import csv
        import io
        from xml.etree import ElementTree
        from outcome_figure import outcomes

        episodes = {
            1: dict(steps=[{}] * 7, stop="Same action for 5 times", score=1),
            2: dict(steps=[{}] * 7, stop="exit", score=0),
            3: dict(steps=[{}] * 30, stop="Reach max steps 30", score=0),
        }
        csv_text, svg = outcomes(episodes)
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(sum(int(row["passed"]) for row in rows), 1)
        self.assertEqual(sum(int(row["failed"]) for row in rows), 2)
        self.assertEqual(
            [row["termination"] for row in rows if int(row["passed"])],
            ["Same action for 5 times"],
        )
        root = ElementTree.fromstring(svg)
        labels = [tag.text for tag in root.findall(".//{*}text")]
        self.assertEqual(labels[-3:], ["All tasks", "1", "2"])
        with self.assertRaises(ValueError):
            outcomes({1: dict(episodes[1], score=None)})

    def test_episode_order_distinguishes_originals_and_replacements(self):
        import csv
        import io
        from verify import episode_table

        def episode(hour):
            return dict(
                reset=dict(at_utc=f"2026-12-28T{hour:02d}:00:00+00:00"),
                steps=[
                    dict(
                        usage={"prompt_tokens": 10, "completion_tokens": 5},
                        request_s=1,
                        finish="stop",
                        parse_error=None,
                    )
                ],
                start_url="http://localhost:8083",
                score=0,
                stop="exit",
                old_task_id=42,
                group="rules",
                runner_commit="79ed1419483cf374f324d991671f64c0c1162dba",
                accelerator="device",
            )

        run = {
            "primary": {30: episode(3)},
            "originals": {30: episode(1)},
            "native": {28: episode(2)},
        }
        rows = list(csv.DictReader(io.StringIO(episode_table(run))))
        from verify import ROOT

        with (ROOT / "commit-map.csv").open() as stream:
            revisions = {r["as_run"]: r["published"] for r in csv.DictReader(stream)}
        raw = run["primary"][30]["runner_commit"]
        self.assertEqual({r["runner_commit"] for r in rows}, {revisions[raw]})
        self.assertEqual([r["phase"] for r in rows], ["primary", "native", "isolated"])
        self.assertEqual(
            [r["result_set"] for r in rows], ["originals", "native", "primary"]
        )
        self.assertEqual(rows[-1]["record"], "primary/030.json")
        run["primary"][30] = episode(0)
        with self.assertRaisesRegex(ValueError, "Reset times"):
            episode_table(run)

    def test_runner_crosswalk_rejects_inconsistent_records(self):
        from io import StringIO
        from source_map import ROOT, check_map

        header, row, *_ = (ROOT / "commit-map.csv").read_text().splitlines()
        raw, target, digest = row.split(",")
        for record, error in (
            (f"{raw},{target},{'0' * 64}", "inputs differ"),
            (f"{raw},{'0' * 40},{digest}", "Missing published"),
            (f"{row}\n{row}", "repeated"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                check_map(StringIO(f"{header}\n{record}\n"))

    def test_usage_limits(self):
        from verify import check_usage

        def check(prompt, generated, total):
            check_usage(
                dict(
                    prompt_tokens=prompt,
                    completion_tokens=generated,
                    total_tokens=total,
                ),
                2048,
            )

        check(30720, 2048, 32768)
        for example in [(30721, 2048, 32769), (1, 2049, 2050), (4, 2, 7), (0, 1, 1)]:
            with self.assertRaisesRegex(ValueError, "Token accounting"):
                check(*example)

    def test_interruption_compares_every_request(self):
        import json
        from verify import ROOT, interrupted_attempt

        data = json.loads((ROOT / "results/interrupted-096.json").read_text())
        old = data["runner_commit"]
        retry = dict(
            reset={"at_utc": "2026-12-29T00:00:00+00:00"},
            runner_commit=data["retry_commit"],
            task_id=data["task_id"],
            server_sha256=data["server"],
            steps=data["dispatches"],
            score=0,
        )
        self.assertTrue(interrupted_attempt(data, retry, old)["same_input_sequence"])
        shorter = dict(retry, steps=retry["steps"][:-1])
        report = interrupted_attempt(data, shorter, old)
        self.assertFalse(report["same_input_sequence"])
        self.assertFalse(report["same_usage_sequence"])
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            interrupted_attempt(data, dict(retry, runner_commit=old), old)

    def test_forum_interruption_write_receipt(self):
        import json
        from verify import ROOT, interrupted_attempt

        record = json.loads((ROOT / "results/interrupted-135.json").read_text())
        retry = dict(
            reset={"at_utc": "2026-12-29T00:00:00+00:00"},
            runner_commit=record["retry_commit"],
            task_id=record["task_id"],
            server_sha256=record["server"],
            steps=record["dispatches"],
            score=0,
        )
        old = record["runner_commit"]
        report = interrupted_attempt(record, retry, old)
        self.assertEqual(report["submissions_created"], 0)
        self.assertEqual(report["comments_created"], 0)
        record["check"]["comments_created"] = 1
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            interrupted_attempt(record, retry, old)

    def test_failure_sample(self):
        from verify import failure_sample

        cohort = {i: {"score": int(i == 2)} for i in range(32)}
        selected = failure_sample(cohort)
        self.assertEqual(len(selected), 30)
        self.assertEqual(set(selected), set(range(32)) - {2, 14})
        self.assertEqual(selected, failure_sample(dict(reversed(cohort.items()))))
        self.assertEqual(failure_sample({0: cohort[0], 2: cohort[2]}), [0])

    def test_review_uses_recorded_transition(self):
        from verify import review_table

        step = dict(
            state={"html": "Archive"},
            raw={"content": "click(7)"},
            command="click(7)",
            action="CLICK",
            element="7",
            parse_error=None,
        )
        episode = dict(
            task_id=9,
            intent="Find the account",
            steps=[step],
            final_state={"html": "Nothing here"},
            score=0,
        )
        note = dict(
            task_id=9,
            decision=1,
            field="after",
            quote="Nothing here",
            category="navigation",
            finding="The selected page is empty.",
        )
        run = {9: episode, 15: {"score": 1}}
        self.assertEqual(
            review_table(run, [note]), "category,count,task_ids\nnavigation,1,9\n"
        )
        for notes in (
            [],
            [note, note],
            [dict(note, task_id=15)],
            [dict(note, decision=0)],
            [dict(note, field="before")],
            [dict(note, quote="")],
            [dict(note, finding=" ")],
        ):
            with self.assertRaises(ValueError):
                review_table(run, notes)

    def test_units_and_denominators(self):
        step = {
            "request_s": 2,
            "finish": "stop",
            "usage": {"prompt_tokens": 32, "completion_tokens": 5},
            "action": "CLICK",
            "parse_error": None,
            "execution_error": "",
        }
        bad = dict(step, action="NONE", parse_error="malformed", request_s=4)
        episodes = [
            {"steps": [step, dict(step, action="STOP")], "stop": "exit", "score": 1},
            {"steps": [bad], "stop": "Failed to parse actions for 5 times", "score": 0},
        ]
        row = metrics(episodes)
        self.assertEqual(row["success_pct"], 50)
        self.assertEqual(row["steps_per_episode"], 1.5)
        self.assertEqual(row["exit_pct"], 50)
        self.assertEqual(row["invalid_pct"], 33.33)
        self.assertEqual(row["mean_request_s"], 2.67)
        self.assertEqual(row["total_generated"], 15)
        episodes[0]["accelerator"] = "GPU A"
        episodes[1]["accelerator"] = "GPU B"
        mixed = metrics(episodes)
        self.assertEqual(mixed["accelerator"], "Mixed")
        self.assertIsNone(mixed["mean_request_s"])
        self.assertIsNone(mixed["median_request_s"])
        self.assertEqual(metrics(episodes[1:])["mean_request_s"], 4)
        self.assertEqual(metrics(episodes[1:])["accelerator"], "GPU B")

    def test_latency_and_optional_reasoning_usage(self):
        from verify import check_usage

        usage = dict(
            prompt_tokens=11,
            completion_tokens=8,
            total_tokens=19,
            completion_tokens_details={"reasoning_tokens": 5},
        )
        click = dict(
            usage=usage,
            action="CLICK",
            request_s=1,
            browser_s=3,
            raw=dict(content="click"),
            finish="stop",
            parse_error=None,
        )
        stop = dict(
            usage=usage,
            action="STOP",
            request_s=2,
            raw=dict(content="exit"),
            finish="stop",
            parse_error=None,
        )
        episodes = [dict(steps=[click, stop], score=1, stop="exit")]
        row = metrics(episodes)
        self.assertEqual(row["reported_reasoning_tokens"], 10)
        self.assertEqual(row["total_generated"], 16)
        self.assertEqual(row["mean_request_s"], 1.5)
        self.assertEqual(row["mean_browser_s"], 3)
        self.assertEqual(row["mean_request_and_browser_s"], 3)
        stop["usage"] = dict(usage, completion_tokens_details=None)
        self.assertIsNone(metrics(episodes)["reported_reasoning_tokens"])
        with self.assertRaises(ValueError):
            check_usage(
                dict(usage, completion_tokens_details={"reasoning_tokens": 9}), 2048
            )

    def test_pending(self):
        with self.assertRaises(ValueError):
            metrics([{"score": None, "steps": []}])

    def test_reset_and_three_tab_task(self):
        import hashlib

        from verify import check_reset

        episode = {
            "start_url": "a |AND| b |AND| c",
            "sites": ["shopping"],
            "steps": [{"state": {"html": "first"}}],
            "reset": {
                "initial_html_sha256": hashlib.sha256(b"first").hexdigest(),
                "contexts": 1,
                "pages": 3,
                "login_attempts": ["shopping"],
                "site_reset_requested": False,
                "browser_version": "test",
            },
        }
        check_reset(episode)
        episode["reset"]["pages"] = 1
        with self.assertRaisesRegex(ValueError, "browser reset"):
            check_reset(episode)
        episode["reset"]["pages"] = 3
        episode["steps"][0]["state"]["html"] = "edited"
        with self.assertRaisesRegex(ValueError, "Initial observation"):
            check_reset(episode)

    def test_first_stop_and_priority(self):
        from verify import stopping_rule

        steps = [{"action": "CLICK", "raw": {"content": str(i)}} for i in range(30)]
        miss = {"action": "NONE", "raw": {"content": None}}
        self.assertEqual(stopping_rule(steps[:25] + [miss] * 5), "Reach max steps 30")
        self.assertEqual(
            stopping_rule(steps[:24] + [miss] * 5),
            "Failed to parse actions for 5 times",
        )
        self.assertEqual(stopping_rule(steps[:29] + [{"action": "STOP"}]), "exit")
        self.assertEqual(stopping_rule([steps[0]] * 5), "Same action for 5 times")
        with self.assertRaisesRegex(ValueError, "after termination"):
            stopping_rule([steps[0]] * 6)
        with self.assertRaisesRegex(ValueError, "no terminal"):
            stopping_rule(steps[:2])

    def test_pair_subset(self):
        import csv
        import io
        from replay import digest
        from verify import matched_table, paired

        def mock(i, success, truncated=False):
            step = {
                "action": "STOP",
                "parse_error": None,
                "usage": {"completion_tokens": 9, "prompt_tokens": 10},
                "request_s": 1,
                "finish": "stop",
                "messages_sha256": digest([{"role": "user", "content": "page"}]),
            }
            length = dict(step, action="NONE", parse_error="invalid", finish="length")
            return {
                "old_task_id": i,
                "sites": ["gitlab"],
                "intent": "fixture",
                "group": "rules",
                "start_url": "x",
                "score": success,
                "steps": ([length] if truncated else []) + [step],
                "stop": "exit",
            }

        main = {9: mock(9, 1), 0: mock(0, 0), 17: mock(17, 0), 10: mock(10, 1)}
        other = {17: mock(17, 1), 0: mock(0, 1), 9: mock(9, 0, True)}
        other[9]["steps"][0]["messages_sha256"] = digest(
            [{"role": "user", "content": "changed page"}]
        )
        result = paired(main, other)
        row = result["blocks"][0]
        self.assertEqual(row["ids"], [0, 9, 17])
        self.assertEqual(row["gained_ids"], [0, 17])
        self.assertEqual(row["lost_ids"], [9])
        self.assertEqual(row["primary"]["successes"], 1)
        self.assertEqual(row["variant"]["episodes_with_truncation"], 1)
        self.assertEqual(row["paired_change_pp"], 33.33)
        self.assertEqual(row["outcome_flips"], 3)
        self.assertEqual(len(result["unpaired_ids"]), 15)
        self.assertEqual(result["blocks"][1]["paired_change_pp"], 0)
        self.assertEqual(result["blocks"][2]["paired_change_pp"], 100)
        blocks = {b["block"]: b for b in result["blocks"]}
        self.assertEqual(blocks["initial_messages_equal"]["ids"], [0, 17])
        self.assertEqual(blocks["initial_messages_equal"]["paired_change_pp"], 100)
        self.assertEqual(blocks["initial_messages_different"]["lost_ids"], [9])
        repeated = {0: mock(0, 0), 9: mock(9, 1), 10: mock(10, 1)}
        text = matched_table(dict(primary=main, native=other, repeat=repeated))
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual([r["lite_id"] for r in rows], ["0", "9"])
        self.assertEqual([r["same_initial_messages"] for r in rows], ["1", "0"])
        self.assertEqual(rows[1]["native_tokens"], "18")
        self.assertEqual(rows[1]["native_score"], "0")
        self.assertEqual(rows[1]["repeat_score"], "1")
        only_equal = paired(main, {0: other[0]})
        self.assertEqual(
            [b["block"] for b in only_equal["blocks"]],
            ["all", "core", "initial_messages_equal"],
        )
        with self.assertRaisesRegex(ValueError, "unmatched"):
            paired(main, {10: mock(10, 1)})
        with self.assertRaisesRegex(ValueError, "intent"):
            paired(main, {0: dict(other[0], intent="changed")})

    def test_contract_on_all_task_ids(self):
        import hashlib
        import json
        import tempfile
        from collections import Counter
        from pathlib import Path
        from urllib.parse import urlsplit

        from protocol import params
        from study import tasks, prompt
        from replay import digest
        from verify import MODEL, REV, REVISION, load_runs, table

        def test_step(i):
            sent = prompt().construct(
                [{"observation": {"text": "first"}}],
                tasks[i]["intent"],
                {"action_history": ["None"]},
            )
            return dict(step, raw={"content": "exit"}, messages_sha256=digest(sent))

        self.assertEqual(
            Counter(urlsplit(t["start_url"]).port for t in tasks.values()),
            {8082: 46, 8083: 35, 9001: 32, 9003: 31, 8080: 21},
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "primary").mkdir()
            raw = root / "primary/009.json"
            step = {
                "action": "STOP",
                "state": {"html": "first"},
                "request_s": 2,
                "finish": "stop",
                "parse_error": None,
                "usage": {
                    "completion_tokens": 5,
                    "prompt_tokens": 14,
                    "total_tokens": 19,
                },
            }
            settings = params(42, False)
            self.assertEqual(settings["model"], MODEL)
            episode = {
                "kind": "episode",
                "task_id": 9,
                "old_task_id": tasks[9]["old_task_id"],
                "harness": REV,
                "weights": REVISION,
                "settings": settings,
                "sites": ["gitlab"],
                "start_url": "http://localhost:9001",
                "group": "rules",
                "steps": [test_step(9)],
                "intent": tasks[9]["intent"],
                "stop": "exit",
                "score": 1,
                "rule_factor": 1,
                "judge_messages": [],
                "reset": {
                    "initial_html_sha256": hashlib.sha256(b"first").hexdigest(),
                    "browser_version": "test",
                    "pages": 1,
                    "contexts": 1,
                    "site_reset_requested": False,
                    "login_attempts": ["gitlab"],
                },
            }
            raw.write_text(json.dumps(episode))
            manifest = {"runs": [{"name": "primary", "ids": [9]}]}
            p = root / "manifest.json"
            p.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "reason"):
                load_runs(root)
            manifest["excluded"] = {str(i): "fixture" for i in range(165) if i != 9}
            p.write_text(json.dumps(manifest))
            self.assertIn("GitLab,1,1", table(load_runs(root)["primary"])[0])
            for key, change in (
                ("settings", params(43, False)),
                ("old_task_id", tasks[8]["old_task_id"]),
                ("reset", dict(episode["reset"], login_attempts=[])),
                ("kind", "fixture"),
                ("score", 0),
            ):
                raw.write_text(json.dumps(dict(episode, **{key: change})))
                with self.assertRaises(ValueError):
                    load_runs(root)

            # The audit must run the same settings check on the primary records.
            from unittest.mock import patch
            from blind import main
            from study import get_site_comb_from_filepath, group

            sample_ids = [
                i
                for i, t in tasks.items()
                if group(t) == "rules"
                and len(t["sites"]) == 1
                and " |AND| " not in t["start_url"]
            ][:20]
            self.assertIn(9, sample_ids)
            for n, i in enumerate(sample_ids):
                task = tasks[i]
                login = (
                    get_site_comb_from_filepath(task["storage_state"])
                    if task["storage_state"]
                    else []
                )
                case = dict(
                    episode,
                    task_id=i,
                    steps=[test_step(i)],
                    old_task_id=task["old_task_id"],
                    reset=dict(episode["reset"], login_attempts=login),
                    sites=task["sites"],
                    start_url=task["start_url"],
                    intent=task["intent"],
                    score=n % 2,
                    rule_factor=n % 2,
                    final_state=step["state"],
                    page_evidence=[],
                )
                (root / "primary" / f"{i:03d}.json").write_text(json.dumps(case))
            with (
                patch(
                    "sys.argv",
                    ["blind.py", str(root / "primary"), str(root / "review")],
                ),
                patch("builtins.print"),
            ):
                main()
            exported = list((root / "review").glob("*.json"))
            self.assertEqual(len(exported), 20)
            for path in exported:
                packet = json.loads(path.read_text())
                self.assertNotIn("score", packet)
                self.assertNotIn("settings", packet)
