"""Recompute the scripted environment checks independently of policy and judge calls."""

import csv
import io
import json
import math
import re

from prepare import REV


def reference_times(text):
    return [
        60 * int(h or 0) + int(m) for h, m in re.findall(r"(?:(\d+)h )?(\d+)min", text)
    ]


def route_row(task_id, sequence, item, reference):
    origin, destination = item["fields"]
    coords = ";".join(f"{p['lon']},{p['lat']}" for p in item["fields"])
    mode = item["mode"]
    if item["request_path"] != f"/osrm/{mode}/route/v1/driving/{coords}":
        raise ValueError("Routing coordinates differ from the selected places")
    if {"car": 1, "foot": 2}[mode] != item["mode_index"]:
        raise ValueError("Wrong mode")
    if origin["bounds"] != destination["bounds"]:
        raise ValueError("View changed while entering the two names")
    minutes = math.floor(item["duration_s"] / 60 + 0.5)
    time = f"{minutes // 60}:{minutes % 60:02d}"
    if not item["display"].endswith(f"Time: {time}."):
        raise ValueError("Rendered time does not match routing response")
    return {
        "lite_id": task_id,
        "sequence": sequence,
        "fragment": item["fragment"] or "default",
        "mode": mode,
        "origin": origin["label"],
        "destination": destination["label"],
        "latitude": destination["lat"],
        "longitude": destination["lon"],
        "distance_m": item["distance_m"],
        "duration_s": item["duration_s"],
        "display_time": time,
        "minutes": minutes,
        "reference_minutes": reference,
        "matches_time": int(minutes == reference),
    }


def map_observations(record):
    if record["kind"] != "environment_probe" or record["harness"] != REV:
        raise ValueError("Not a released-environment probe")
    if record["viewport"] != {"width": 1280, "height": 720}:
        raise ValueError("Different viewport")
    routes = record["routes_69"]
    views = [r["fragment"] for r in routes]
    if views != ["", "#map=7/40.44/-75.10254", "#map=7/40.44/-75.10254", ""]:
        raise ValueError("Unexpected view sequence")
    for r in routes:
        a, b = r["fields"]
        if (a["query"], b["query"], r["mode"]) != ("Pittsburgh", "Philadelphia", "car"):
            raise ValueError("Query or mode changed")
        first = routes[0]["fields"][0]
        if (a["lat"], a["lon"]) != (first["lat"], first["lon"]):
            raise ValueError("Different origins")
    boxes = [list(map(float, r["fields"][0]["bounds"].split(","))) for r in routes]
    if (
        boxes[0] != boxes[3]
        or boxes[1] != boxes[2]
        or boxes[0][::2] != boxes[1][::2]
        or not (boxes[0][1] > boxes[1][1] and boxes[0][3] > boxes[1][3])
    ):
        raise ValueError("Expected the same longitude bounds and a southward shift")
    refs = record["references"]
    (target,) = reference_times(refs["69"][0])
    drive, walk = reference_times(refs["3"][0])
    if [r["mode"] for r in record["routes_3"]] != ["car", "foot"]:
        raise ValueError("Expected driving then walking for ID 3")
    rows = [
        route_row(3, n, r, t)
        for n, (r, t) in enumerate(zip(record["routes_3"], (drive, walk)), 1)
    ]
    rows.extend(route_row(69, n, r, target) for n, r in enumerate(routes, 1))
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    (postcode,) = refs["15"]
    return {
        "place-routes.csv": stream.getvalue(),
        "place-checks.json": json.dumps(
            {
                "id15_first_matches": postcode in record["search_15"][0],
                "id15_results": record["search_15"],
                "id3_time_matches": [bool(r["matches_time"]) for r in rows[:2]],
                "id69_same_within_view": routes[0] == routes[3]
                and routes[1] == routes[2],
                "id69_reference_minutes": target,
                "id69_minutes": [r["minutes"] for r in rows[2:]],
                "id69_first_pair_difference_min": rows[2]["minutes"]
                - rows[3]["minutes"],
                "id69_destinations": [r["destination"] for r in rows[2:]],
            },
            indent=2,
        )
        + "\n",
    }
