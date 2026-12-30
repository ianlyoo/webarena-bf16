"""Check the comparison wiring with generated episodes. The fixture never runs a model."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import csv
import io

import repair_runs as study


class RepairStudyTests(TestCase):
    def test_same_device_and_single_session(self):
        a = {"device": "device A"}
        b = {"device": "device B"}
        study.check_devices("full", "device A", {"one": a, "two": a})
        study.check_devices("cohort", "device A", {"one": b})
        for design, actual in (
            ("full", {}), ("full", {"one": b}),
            ("full", {"one": a, "two": b}), ("cohort", {"one": a, "two": a}),
            ("cohort", {"one": a, "two": b}),
        ):
            with self.assertRaises(ValueError):
                study.check_devices(design, "device A", actual)

    def test_reconstruct_end(self):
        when = datetime(2026, 1, 1, tzinfo=timezone.utc)
        group = {i: dict(reset={"at_utc": when.isoformat()}, reset_s=2, wall_s=i)
                 for i in (15, 17, 11)}
        self.assertEqual(study.end_time(group), when + timedelta(seconds=15))

    def test_shared_store_only(self):
        order = [("store", {"shopping": [4, 7], "gitlab": [9]}),
                 ("map", {"shopping_admin": [1]})]
        labels = {"4":"shared", "7":"shared", "9":"shared", "1":"alone"}
        self.assertTrue(study.check_lanes(labels, order, True))
        for invalid in ({}, {**labels, "1":"shared"}, {**labels, "4":"alone"}):
            with self.assertRaises(ValueError):
                study.check_lanes(invalid, order, True)
        with self.assertRaises(ValueError):
            study.check_lanes(labels, order, False)

    def test_first_difference_compares_only_parser_inputs_and_outputs(self):
        a = dict(messages_sha256="a", raw={"content": "go"}, command="go",
                 action="NONE", element="", parse_error="unsupported")
        other = dict(a, raw={"content": "go", "reasoning": "changed"})
        parsed = dict(a, action="WAIT", parse_error=None)
        reply = dict(parsed, raw={"content": "wait"})
        prompt = dict(reply, messages_sha256="b")
        for step, label in ((parsed, "parse"), (reply, "reply"), (prompt, "messages")):
            self.assertEqual(study.path_difference([a, a], [other, step]), (1, label))
            self.assertEqual(study.path_difference([step], [a]), (0, label))
        self.assertEqual(study.path_difference([a], []), (0, "length"))
        self.assertEqual(study.path_difference([a], [other]), (1, "none"))

    def exercise(self, design, last=study.CUTOFF):
        ids = list(range(165)) if design == "full" else [4, 9]
        spec = study.conditions(design)
        called = []

        def saved(path):
            if path.name == "lanes.json":
                return {str(i): "alone" for i in ids}
            if path.name == "manifest.json":
                if path.parent.name == "matched":
                    return {"runner": "control"}
                return {"design": design, "completed": list(spec), "runner": "patch"}
            return {}

        def scope(results, selected):
            self.assertEqual(selected, design)
            yield "test-replay.csv", "ok"
            return ids

        def group(seed, repaired, selected):
            return {
                i: dict(
                    task_id=i, score=int(repaired), wall_s=3.0, stop="exit",
                    server_sha256="example", reset_s=1.0,
                    reset={"at_utc": "2026-01-01T00:00:00+00:00"},
                    settings={"seed": seed, "max_tokens": None if repaired else 2048,
                              "chat_template_kwargs": {"enable_thinking": True}},
                    steps=[dict(messages_sha256="a", raw={"content": "answer"}, element="",
                                action="STOP", command='exit("answer")',
                                usage=dict(prompt_tokens=88, completion_tokens=7),
                                finish="stop", parse_error=None)],
                ) for i in selected
            }

        def new_run(root, name, options, ready, revision, hardware, prior, *, ids, coverage):
            self.assertEqual(options, spec[name])
            self.assertEqual(revision, "patch" if options["repaired"] else "control")
            called.append(name)
            hardware["session"] = {"device": "device A"}
            coverage[name] = {"unique": len(ids)}
            return group(options["seed"], options["repaired"], ids), last

        def control(path, ids, options):
            return group(options["seed"], False, ids)

        with (
            patch.object(study, "read", saved),
            patch.object(study, "check_design", return_value="The accelerator for this study is an device A."),
            patch.object(study, "replay_outputs", scope),
            patch.object(study, "verify_resets", return_value={}),
            patch.object(study, "reset_scope", return_value=""),
            patch.object(study, "server", return_value={"device": "device A"}),
            patch.object(study, "verified_suite", new_run),
            patch("verify.read_run", control),
            patch("verify.sensitivity", return_value={"binary_disagreement_ids": []}),
        ):
            tables = dict(study.outputs(Path("example")))
        self.assertEqual(called, list(spec))
        paths = list(csv.DictReader(io.StringIO(tables["e2-paths.csv"])))
        self.assertEqual(len(paths), 495 if design == "full" else 20)
        self.assertEqual({r["first_difference"] for r in paths}, {"none"})
        rows = list(csv.DictReader(io.StringIO(tables["e2-effects.csv"])))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["outcome"], "credit")
        self.assertEqual(float(rows[0]["delta"]), 1)
        self.assertEqual(int(rows[0]["pairs"]), 495 if design == "full" else 20)
        self.assertEqual(int(rows[0]["n_tasks"]), len(ids))

    def test_full_arm_reuses_matched_control(self):
        self.exercise("full")

    def test_cohort_needs_both_new_arms(self):
        self.exercise("cohort")

    def test_late_cohort(self):
        with self.assertRaisesRegex(ValueError, "cutoff"):
            self.exercise("cohort", study.CUTOFF + timedelta(seconds=1))
