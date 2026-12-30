"""Check the restart boundary against observed screens, status and timing."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from readiness import evidence, findings


class Readiness(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(__file__).resolve().parent / "results/replication/suite44"
        cls.group = {
            int(p.stem): json.loads(p.read_bytes())
            for p in cls.folder.glob("[0-9][0-9][0-9].json")
        }

    def test_named_deletion_and_later_lookup(self):
        case = evidence(self.group, self.folder)
        self.assertEqual(case["completed_before_check"], 162)
        self.assertEqual(case["edit_page"], "Privacy Policy")
        self.assertIn("HTTP 404", findings(case))

    def test_wrong_url_and_time(self):
        with TemporaryDirectory() as directory:
            dest = Path(directory)
            resume = "map-resume-1.json"
            (dest / resume).write_bytes((self.folder / resume).read_bytes())
            path = dest / "readiness.json"
            data = json.loads((self.folder / path.name).read_bytes())
            for change in (
                dict(check_output=[]),
                dict(checked_utc="2000-01-01T00:00:00+00:00"),
            ):
                path.write_text(json.dumps(dict(data, **change)))
                with self.assertRaises(ValueError):
                    evidence(self.group, dest)
