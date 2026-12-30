"""Check seed-wise summaries against an explicit binary pattern."""

import csv
from io import StringIO
from unittest import TestCase
from xml.etree import ElementTree
from stability import stability, grid, findings, discovery_overlap


def example():
    return {
        seed: {
            task: dict(
                settings=dict(seed=seed),
                score=(task >> j) & 1,
                group="rules" if task % 2 else "semantic",
                intent=f"Open {task}",
                start_url="about:blank",
                old_task_id=task,
                sites=["map"],
                reset=dict(initial_html_sha256=str(task if j < 2 else -1)),
            )
            for task in range(165)
        }
        for j, seed in enumerate([42, 43, 44])
    }


class SeedSummary(TestCase):
    def test_mount_order_is_irrelevant_but_target_source_and_mode_matter(self):
        from repeated_runs import identities

        a = dict(target="/data", source_sha256="source-a", writable=True)
        b = dict(target="/tmp", source_sha256="source-b", writable=False)

        def snapshot(mounts):
            return identities(
                [dict(service="site", instance="one", image="app", mounts=mounts)]
            )

        self.assertEqual(snapshot([a, b]), snapshot([b, a]))
        for key, value in [
            ("target", "/other"),
            ("source_sha256", "new"),
            ("writable", False),
        ]:
            self.assertNotEqual(
                snapshot([a, b]), snapshot([b, dict(a, **{key: value})])
            )

    def test_judge_changes_keep_direction_and_rule_checks(self):
        from stability import judge_stability

        groups = {
            s: {
                i: dict(group="rules" if i == 0 else "answer", score=score)
                for i, score in enumerate(scores)
            }
            for s, scores in [(42, [1, 0, 1, 0, 0]), (43, [0, 1, 0, 1, 0])]
        }

        def report(gains, losses, total):
            return dict(
                eligible=4,
                binary_agreements=2,
                secondary_gain_ids=gains,
                secondary_loss_ids=losses,
                combined_secondary_successes=total,
            )

        reports = {42: report([1, 3], [], 4), 43: report([4], [1], 2)}
        result = judge_stability(groups, reports)
        a, b = result["runs"]
        self.assertEqual((a["alternative"], b["alternative"]), (4, 2))
        (pair,) = result["pairs"]
        self.assertEqual(pair["primary_flips"], [1, 2, 3])
        self.assertEqual(pair["secondary_flips"], [1, 2, 4])
        self.assertEqual(pair["same_direction"], [2])
        self.assertEqual(pair["opposite_direction"], [1])
        reports[42]["secondary_gain_ids"] = [0, 1]
        with self.assertRaisesRegex(ValueError, "substitution"):
            judge_stability(groups, reports)

    def test_map_database_and_tile_storage_are_distinct(self):
        from repeated_runs import reset_scope

        def service(name, identity):
            return dict(
                service=name,
                instance=identity,
                mounts=[
                    dict(writable=False, source_sha256="reference"),
                    dict(writable=True, source_sha256="volume-" + identity),
                ],
            )

        rows = [
            dict(
                run=run,
                block="map",
                services=[
                    service(f"lite-{run}-db-1", run),
                    service("lite-tiles", "shared"),
                ],
            )
            for run in ("first", "second")
        ]
        _, db, renderer = csv.reader(StringIO(reset_scope(rows)))
        self.assertEqual(db, ["map", "db-1", "2", "2", "2", "2"])
        self.assertEqual(renderer, ["map", "lite-tiles", "2", "1", "2", "1"])

    def test_cross_protocol_counts_and_overlapping_episodes(self):
        old, fresh = example()[42], example()[42]
        for group, duration in ((old, 1), (fresh, 3)):
            for i, e in group.items():
                e.update(
                    weights="model",
                    harness="release",
                    wall_s=duration,
                    reset_s=0,
                    steps=[dict(messages_sha256=str(i))],
                )
                e["reset"]["at_utc"] = f"2026-01-01T00:{i // 60:02}:{i % 60:02}+00:00"
        fresh[1]["score"], fresh[4]["score"] = 0, 1
        old[4]["judge_messages"] = ["old answer"]
        fresh[4]["judge_messages"] = ["other answer"]
        fresh[1]["steps"][0]["messages_sha256"] = "other"
        result = discovery_overlap(old, fresh)
        self.assertEqual(result["peak_episodes"], {"discovery": 1, "fresh": 3})
        self.assertEqual(result["ids"]["discovery_only"], [1])
        self.assertEqual(result["ids"]["fresh_only"], [4])
        self.assertEqual(result["counts"]["both"], 81)
        self.assertEqual(result["counts"]["neither"], 82)
        self.assertEqual(result["judge_inputs_equal_by_semantic_flip"], {4: False})
        self.assertNotIn(1, result["equal_first_requests"])
        fresh[4]["settings"]["seed"] = 43
        with self.assertRaises(ValueError):
            discovery_overlap(old, fresh)

    def test_fixed_task_frequencies(self):
        report, table, marks = stability(example())
        self.assertEqual(report["frequency"], [21, 63, 61, 20])
        self.assertEqual(report["at_least_once"], 144)
        self.assertEqual(report["baseline"]["counts"], [82, 82, 81])
        self.assertEqual(report["runs"][0]["rule_passes"], 82)
        self.assertEqual(report["baseline"]["always"], list(range(7, 165, 8)))
        self.assertEqual(len(report["baseline"]["sometimes"]), 124)
        a, b, c = report["pairs"]
        self.assertEqual(a["flips"], [i for i in range(165) if i % 4 in (1, 2)])
        self.assertEqual(a["flips"], a["flipped_with_equal_html"])
        self.assertEqual(b["equal_first_html"], [])
        self.assertEqual(c["flipped_with_equal_html"], [])
        rows = list(csv.DictReader(StringIO(table)))
        self.assertEqual(len(rows), 165)
        for i, row in enumerate(rows):
            self.assertEqual(int(row["lite_id"]), i)
            self.assertEqual(int(row["distinct_first_pages"]), 2)
            self.assertEqual([int(row[f"seed_{s}"]) for s in range(42, 45)], marks[i])
        self.assertIn("95% interval", findings(report, {}))

    def test_marks_in_svg(self):
        report, _, marks = stability(example())
        svg = ElementTree.fromstring(grid(report, marks))
        cells = svg.findall("./{*}g/{*}g")
        self.assertEqual(len(cells), 165)
        for i, cell in enumerate(cells):
            self.assertEqual(cell.find("{*}text").text, str(i))
            self.assertTrue(cell.find("{*}title").text.startswith(f"Lite {i} · "))
            bars = cell.findall("{*}rect")[1:]
            self.assertEqual([int(r.get("fill") != "none") for r in bars], marks[i])

    def test_early_landings(self):
        runs = example()
        for remove in (44, 43):
            runs.pop(remove)
            report, _, marks = stability(runs)
            self.assertNotIn("baseline", report)
            self.assertNotIn("95%", findings(report, {}))
            with self.assertRaises(ValueError):
                grid(report, marks)

    def test_noncomparable_runs(self):
        for key, new in [
            ("intent", "other"),
            ("sites", ["reddit"]),
            ("score", 2),
            ("settings", dict(seed=43)),
        ]:
            runs = example()
            runs[42][0][key] = new
            with self.assertRaises(ValueError):
                stability(runs)
        runs = example()
        for run in runs.values():
            run.pop(0)
        with self.assertRaises(ValueError):
            stability(runs)
