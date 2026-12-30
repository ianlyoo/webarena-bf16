import copy
import json
import unittest

from place_metrics import map_observations
from prepare import ROOT
from study import tasks


class MapChecks(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "results/environment/places.json").read_text())

    def test_route_match_needs_visible_labels_and_browser_coordinates(self):
        from place_metrics import route_state

        path = ROOT / "results/environment/place-controls.jsonl"
        records = [json.loads(line) for line in path.read_text().splitlines()]
        record = next(
            r for r in records if r["query"] == "Philadelphia" and not r["fragment"]
        )
        route = record["route"]
        coords = ";".join(
            f"{float(p['lat']):.3f},{float(p['lon']):.3f}" for p in route["fields"]
        )
        state = dict(
            html=record["webrl"],
            url=f"/directions?engine=fossgis_osrm_car&route={coords}",
        )
        row = route_state(state, records)
        self.assertEqual(row["matching_unqualified_controls"], ["default"])
        self.assertEqual(row["display"], [route["display"]])
        for altered in [
            dict(state, url="/directions"),
            dict(
                state,
                html=state["html"].replace(route["fields"][1]["label"], "Philadelphia"),
            ),
            dict(state, html=state["html"].replace(route["display"], "")),
        ]:
            self.assertEqual(
                route_state(altered, records)["matching_unqualified_controls"], []
            )

    def test_reference_and_tables(self):
        for key, recorded in self.data["references"].items():
            spec = tasks[int(key)]["eval"]["reference_answers"]
            self.assertEqual(
                recorded, spec["must_include" if key == "15" else "fuzzy_match"]
            )
        for name, content in map_observations(self.data).items():
            self.assertEqual(
                content,
                (
                    ROOT / ("figures" if name.endswith(".svg") else "tables") / name
                ).read_text(),
            )

    def test_unmatched_route(self):
        for key, value in [
            ("mode", "foot"),
            ("request_path", "/"),
            ("duration_s", 0),
            ("fragment", "#map=3/0/0"),
        ]:
            case = copy.deepcopy(self.data)
            case["routes_69"][1][key] = value
            with self.assertRaises(ValueError):
                map_observations(case)
        self.data["routes_69"][0]["fields"][0]["bounds"] = "-80,40,-79,41"
        with self.assertRaises(ValueError):
            map_observations(self.data)

    def test_control_evidence(self):
        import csv
        import io
        from place_metrics import control_table

        attempts = [
            json.loads(line)
            for line in (ROOT / "results/environment/place-controls.jsonl")
            .read_text()
            .splitlines()
        ]
        table = control_table(self.data, attempts)
        self.assertEqual(table, (ROOT / "tables/place-controls.csv").read_text())
        rows = list(csv.DictReader(io.StringIO(table)))
        self.assertEqual(len(rows), len(attempts))
        for row in rows:
            if row["status"] == "empty_to":
                self.assertFalse(row["webrl_to"] or row["time"])
            else:
                self.assertEqual(row["webrl_to"], row["destination"])
                self.assertEqual(row["webrl_time_visible"], "1")
        with self.assertRaisesRegex(ValueError, "one attempt per view"):
            control_table(self.data, attempts[1:])
        altered = copy.deepcopy(attempts)
        altered[0]["webrl"] = ""
        self.assertNotEqual(control_table(self.data, altered), table)
        altered[0]["lookups"][1]["first"]["lon"] = "0"
        with self.assertRaisesRegex(ValueError, "Resolved place"):
            control_table(self.data, altered)

    def test_shared_time_requires_both_views(self):
        from place_metrics import shared_time_example

        table = (ROOT / "tables/place-controls.csv").read_text()
        self.assertEqual(
            shared_time_example(table), (ROOT / "tables/map-observation.md").read_text()
        )
        with self.assertRaisesRegex(ValueError, "changed across views"):
            shared_time_example(table.replace("Bensalem,", "Other,", 1))
