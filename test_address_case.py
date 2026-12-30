"""The post-task read and episode must concern the same row, site and time."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json

from address_case import evidence, findings


class PostTaskRead(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(__file__).resolve().parent / "results/replication/suite42"
        cls.episodes = {
            int(p.stem): json.loads(p.read_bytes())
            for p in cls.folder.glob("[0-9][0-9][0-9].json")
        }

    def test_readback_and_detail_timing(self):
        case = evidence(self.episodes, self.folder)
        self.assertEqual(case["requested_order"], 299)
        self.assertEqual(case["observed_order"], 2)
        self.assertEqual((case["save"], case["first_detail"]), (12, 13))
        self.assertEqual(
            case["other_admin_tasks_started_before_read"], [126, 145, 149, 150]
        )
        self.assertEqual(case["field"], "Company")
        self.assertIn("after Save", findings(case))

    def test_only_matching_instance_and_query(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)
            (dest / "map.json").write_bytes((self.folder / "map.json").read_bytes())
            post = json.loads((self.folder / "address-read.json").read_bytes())
            for k, v in [
                ("instance", "changed"),
                ("query_sha256", "changed"),
                ("at", "2000-01-01T00:00:00+00:00"),
            ]:
                (dest / "address-read.json").write_text(
                    json.dumps(dict(post, **{k: v}))
                )
                with self.assertRaises(ValueError):
                    evidence(self.episodes, dest)
            wrong = deepcopy(post)
            wrong["rows"][0]["kind"] = "billing"
            wrong["rows"][1]["kind"] = "shipping"
            (dest / "address-read.json").write_text(json.dumps(wrong))
            with self.assertRaisesRegex(ValueError, "Independent read"):
                evidence(self.episodes, dest)

    def test_later_command_reuse(self):
        group = dict(self.episodes)
        group[126] = deepcopy(group[126])
        group[126]["steps"][0]["command"] = group[125]["steps"][10]["command"]
        with self.assertRaisesRegex(ValueError, "Another administrator"):
            evidence(group, self.folder)
