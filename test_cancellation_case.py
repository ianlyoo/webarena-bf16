"""Check the distinction between confirming an action and confirming its target."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cancellation_case import evidence, findings


class Cancellation(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(__file__).resolve().parent / "results/replication/suite44"
        cls.group = {
            int(p.stem): json.loads(p.read_bytes())
            for p in cls.folder.glob("[0-9][0-9][0-9].json")
        }

    def test_status_and_confirmations(self):
        case = evidence(self.group, self.folder)
        self.assertEqual((case["observed_order"], case["requested_order"]), (65, 302))
        self.assertEqual((case["cancel"], case["confirm"], case["claim"]), (7, 8, 9))
        self.assertEqual(
            case["other_admin_tasks_started_before_read"],
            [113, 114, 115, 116, 125, 126],
        )
        self.assertIn("6 later administrator tasks", findings(case))

    def test_confirmation_click_required(self):
        changed = dict(self.group)
        changed[110] = deepcopy(changed[110])
        changed[110]["steps"][7]["execution_error"] = "no click"
        with self.assertRaisesRegex(ValueError, "failed click"):
            evidence(changed, self.folder)

    def test_reject_reversed_statuses(self):
        with TemporaryDirectory() as directory:
            dest = Path(directory)
            (dest / "map.json").write_bytes((self.folder / "map.json").read_bytes())
            receipt = json.loads((self.folder / "cancellation-read.json").read_bytes())
            a, b = receipt["rows"]
            a["increment_id"], b["increment_id"] = b["increment_id"], a["increment_id"]
            (dest / "cancellation-read.json").write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, "Independent order read"):
                evidence(self.group, dest)
