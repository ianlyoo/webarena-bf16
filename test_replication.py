from unittest import TestCase
from replication import schedule, conditions
from protocol import params


class Replication(TestCase):
    def test_blocks(self):
        blocks = schedule()
        self.assertEqual([len(b["joint"]) for b in blocks.values()], [5, 5])
        self.assertEqual(blocks["map"]["joint"], [23, 64, 102, 155, 158])
        self.assertEqual(blocks["store"]["joint"], [127, 144, 146, 147, 161])
        ids = [i for b in blocks.values() for group in b.values() for i in group]
        self.assertEqual(sorted(ids), list(range(165)))
        self.assertEqual(blocks["map"]["shopping_admin"][0], 0)
        self.assertIn(115, blocks["map"]["shopping_admin"])
        self.assertEqual(len(blocks["store"]["shopping"]), 45)

    def test_order(self):
        from replication import phases
        self.assertEqual(list(conditions()), ["suite42", "suite43", "suite44", "thinking42"])
        self.assertEqual(params(**conditions()["thinking42"]), params(42, True))
        self.assertEqual([k for k in conditions() if k.startswith("suite")],
                         ["suite42", "suite43", "suite44"])
        self.assertEqual(params(**conditions()["suite42"]), params(42, False))
        ordered = list(phases())
        self.assertEqual([k for k, _ in ordered], ["store", "map", "map", "store", "map", "store"])
        joint = [i for _, group in ordered[2:] for i in group["joint"]]
        self.assertEqual(joint, sorted(joint))
        self.assertEqual(len(joint), 10)
        self.assertEqual(sorted(i for _,g in ordered for ids in g.values() for i in ids), list(range(165)))


class ResetTest(TestCase):
    def test_instance_identity_and_scope(self):
        from replication import verify_resets
        from copy import deepcopy

        service = dict(
            service="lite-one-shopping_admin",
            image="admin",
            memory=3072 * 2**20,
            instance="distinct",
            mounts=[],
            created="2026-12-28T09:00:00Z",
            started="2026-12-28T09:01:00Z",
        )
        a = dict(
            run="one",
            block="admin",
            ready_utc="2026-12-28T09:02:00Z",
            services=[service],
        )
        b = deepcopy(a)
        b["run"] = "two"
        b["services"][0]["service"] = "lite-two-shopping_admin"
        with self.assertRaisesRegex(ValueError, "reused"):
            verify_resets([a, b])
        b["services"][0]["instance"] = "different"
        self.assertEqual(len(verify_resets([a, b])), 2)
        b["services"][0]["mounts"] = [dict(target="/data", writable=True)]
        with self.assertRaisesRegex(ValueError, "storage"):
            verify_resets([a, b])

    def test_disjoint_lanes_overlap_but_joint_task_waits(self):
        from replication import check_order
        from datetime import datetime

        def episode(second):
            return dict(
                reset=dict(at_utc=f"2026-12-28T10:00:{second:02d}+00:00"),
                wall_s=6,
                reset_s=1,
            )

        block = {"admin": [0, 1], "map": [2], "joint": [3]}
        ready = datetime.fromisoformat("2026-12-28T10:00:00+00:00")
        records = {0: episode(1), 1: episode(8), 2: episode(4), 3: episode(15)}
        check_order(records, block, ready)
        for task, timestamp in ((1, 3), (3, 11)):
            with self.assertRaises(ValueError):
                check_order({**records, task: episode(timestamp)}, block, ready)

    def test_server_log_and_cost_comparison(self):
        import json
        from pathlib import Path
        from repeated_runs import server, compare

        root = Path(__file__).parent / "results"
        example = json.loads((root / "primary/000.json").read_text())
        record = server(root, example["server_sha256"])
        self.assertEqual(record["memory_mib"], 81920)
        results = compare([{0: example}], [{0: example}], {0: "map"})
        row = results["by_seed"][0]
        self.assertEqual(row["initial_html_equal"]["ids"], [0])
        self.assertEqual(row["costs"]["delta"]["generated_tokens"], 0)
        self.assertEqual(row["costs"]["base"]["decisions"], 13)


class NoDocumentTest(TestCase):
    def test_rootless_page(self):
        from study import ScriptBrowserEnv
        from browser_env.html_tools.fetch import get_parsed_html

        class NoRoot:
            def wait_for_timeout(self, delay):
                pass

            def evaluate(self, expr):
                if "outerHTML" in expr:
                    assert "?.outerHTML" in expr
                    return None
                return 0

        self.assertEqual(get_parsed_html(NoRoot()), {"html": ""})
