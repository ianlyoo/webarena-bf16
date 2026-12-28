"""Recompute the scripted environment checks independently of policy and judge calls."""

import csv
import io
import json
import math
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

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
        "route-view.svg": route_figure(rows[2:], boxes),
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


def route_figure(rows, boxes):
    """Plot both selected destinations against the actual latitude ranges in the requests."""
    if any(
        any(a[k] != b[k] for k in ("destination", "latitude", "longitude", "minutes"))
        for a, b in ((rows[0], rows[3]), (rows[1], rows[2]))
    ):
        raise ValueError("Cannot collapse differing destinations within a view")
    low = math.floor(min(box[1] for box in boxes))
    high = math.ceil(max(box[3] for box in boxes))

    def x(lat):
        return round(183 + (lat - low) * 497 / (high - low), 2)

    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="311" viewBox="0 0 1100 311" role="img">',
        "<title>Driving from Pittsburgh to Philadelphia using two map views</title>",
        "<desc>Bars show the latitude range given to the place search. Dots mark the selected destination. The route time in bold matches the benchmark reference.</desc>",
        '<rect width="1100" height="311" fill="white"/>',
        '<g font-family="Arial, Helvetica, sans-serif" fill="#142D42" font-size="21">',
        '<text x="15" y="34" font-size="27" font-weight="bold">Which Philadelphia did the map select?</text>',
        '<rect x="15" y="59" width="40" height="14" fill="#A9C9DF"/>',
        '<text x="66" y="73">Visible latitude range</text>',
        '<circle cx="327" cy="66" r="8" fill="#9E3F09"/>',
        '<text x="345" y="73">Selected destination</text>',
        '<path d="M15 94H1085" stroke="#B6C7D1"/>',
        '<g font-weight="bold"><text x="15" y="126">Map view</text><text x="182" y="126">Latitude (°N)</text><text x="728" y="126">Destination</text><text x="1080" y="126" text-anchor="end">Drive time</text></g>',
    ]
    for degree in range(low, high + 1):
        pos = x(degree)
        svg.append(
            f'<path d="M{pos} 144V238" stroke="#D4DEE5"/><text x="{pos}" y="263" text-anchor="middle" font-size="19" fill="#354F63">{degree}</text>'
        )
    for row, box, label, y in zip(
        rows[:2], boxes[:2], ("Default", "Farther south"), (166, 218)
    ):
        location = row["destination"]
        if "Jefferson County, New York" in location:
            place = "Philadelphia, NY"
        elif "Philadelphia County" in location:
            place = "Philadelphia, PA"
        else:
            raise ValueError("Review the geographic label")
        lat = float(row["latitude"])
        if not box[1] <= lat <= box[3]:
            raise ValueError("Selected place outside plotted view")
        weight = "bold" if row["matches_time"] else "normal"
        svg.extend(
            [
                f'<text x="15" y="{y + 7}">{label}</text>',
                f'<line x1="{x(box[1])}" x2="{x(box[3])}" y1="{y}" y2="{y}" stroke="#A9C9DF" stroke-width="19"/>',
                f'<circle cx="{x(lat)}" cy="{y}" r="10" fill="#9E3F09" stroke="white" stroke-width="2"/>',
                f'<text x="728" y="{y + 7}">{place}</text>',
                f'<text x="1080" y="{y + 7}" text-anchor="end" font-weight="{weight}">{row["display_time"]}</text>',
            ]
        )
    svg.append(
        '<text x="15" y="300" font-size="19" fill="#354F63">Bold indicates the reference time (h:mm). Map data © OpenStreetMap contributors.</text>'
    )
    svg.append("</g></svg>")
    return "\n".join(svg) + "\n"


class RouteFields(HTMLParser):
    origin = destination = None

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "input" and fields.get("placeholder") == "From":
            self.origin = fields.get("data-value")
        if tag == "input" and fields.get("placeholder") == "To":
            self.destination = fields.get("data-value")


def control_table(baseline, attempts):
    """Check each control against the saved view and the actual post-route text."""
    views = {r["fragment"]: r for r in baseline["routes_69"]}
    targets = {r["request_path"] for r in views.values()}
    grouped = {}
    rows = []
    for record in attempts:
        if (
            record["kind"] != "place_control"
            or record["harness"] != REV
            or record["viewport"] != baseline["viewport"]
            or record["browser"] != baseline["browser"]
        ):
            raise ValueError("Control protocol mismatch")
        view = record["fragment"]
        original = views[view]
        query = record["query"]
        geocoded = bool(record["lookups"])
        mode = "search" if geocoded else "direct"
        grouped.setdefault((mode, query), []).append(view)
        status = record["status"]
        row = {
            "method": mode,
            "query": query,
            "map_view": "south" if view else "default",
            "status": status,
            "osm_type": "",
            "osm_id": "",
            "latitude": "",
            "longitude": "",
            "destination": "",
            "distance_m": "",
            "duration_s": "",
            "time": "",
            "webrl_to": "",
            "webrl_time_visible": "",
        }
        if geocoded:
            start, end = record["lookups"]
            if (
                start["query"] != "Pittsburgh"
                or end["query"] != query
                or start["bounds"] != end["bounds"]
                or start["bounds"] != original["fields"][0]["bounds"]
            ):
                raise ValueError("Geocoder input or map bounds changed")
            if status == "empty_to":
                if end["count"] or end["first"] is not None or "route" in record:
                    raise ValueError("Invalid empty search")
                rows.append(row)
                continue
            place = end["first"]
            row.update(osm_type=place["osm_type"], osm_id=place["osm_id"])
        if status != "routed":
            raise ValueError("Unexpected control status")
        route = record["route"]
        a, b = route["fields"]
        if (
            route["fragment"] != view
            or route["mode"] != "car"
            or any(a[k] != original["fields"][0][k] for k in ("lat", "lon"))
        ):
            raise ValueError("Different view, mode or origin")
        if geocoded:
            for lookup, field in zip(record["lookups"], route["fields"]):
                first = lookup["first"]
                if (
                    any(field[k] != first[k] for k in ("lat", "lon"))
                    or field["label"] != first["display_name"]
                    or lookup["query"] != field["query"]
                    or field["bounds"] != lookup["bounds"]
                ):
                    raise ValueError("Resolved place mismatch")
        elif (
            route["request_path"] not in targets
            or query != a["query"] + ";" + b["query"]
            or query != ";".join(f"{p['lat']},{p['lon']}" for p in (a, b))
        ):
            raise ValueError("Direct route does not use original coordinates")
        route_data = route_row(69, len(rows) + 1, route, None)
        parser = RouteFields()
        parser.feed(record["webrl"])
        row.update(
            latitude=b["lat"],
            longitude=b["lon"],
            destination=b["label"],
            distance_m=route_data["distance_m"],
            duration_s=route_data["duration_s"],
            time=route_data["display_time"],
            webrl_to=parser.destination or "",
            webrl_time_visible=int(route["display"] in record["webrl"]),
        )
        rows.append(row)
    if not rows or any(
        len(pair) != len(views) or set(pair) != set(views) for pair in grouped.values()
    ):
        raise ValueError("Each query needs one attempt per view")
    dest = io.StringIO()
    writer = csv.DictWriter(dest, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return dest.getvalue()


def route_state(state, controls):
    """Use the submitted HTML for visible cues. The URL is separate browser evidence."""
    html = state["html"]
    parsed = RouteFields()
    parsed.feed(html)
    url = parse_qs(urlsplit(state["url"]).query)
    matches = []
    for control in controls:
        if control["query"] != "Philadelphia" or control["status"] != "routed":
            continue
        route = control["route"]
        start, end = route["fields"]
        coords = ";".join(
            f"{float(p['lat']):.3f},{float(p['lon']):.3f}" for p in (start, end)
        )
        if (
            (parsed.origin, parsed.destination) == (start["label"], end["label"])
            and route["display"] in html
            and url.get("route") == [coords]
            and url.get("engine") == ["fossgis_osrm_car"]
        ):
            matches.append(control["fragment"] or "default")
    return dict(
        origin=parsed.origin,
        destination=parsed.destination,
        display=re.findall(r'Distance: [^"<>]{1,30}?\. Time: \d+:\d\d\.', html)[:1],
        browser_route=url.get("route", []),
        matching_unqualified_controls=matches,
    )


def policy_route(episode, folder):
    from replay import replay

    if episode["task_id"] != 69:
        raise ValueError("Expected the Pittsburgh to Philadelphia task")
    replay(episode)
    controls = [
        json.loads(line)
        for line in (folder / "place-controls.jsonl").read_text().splitlines()
    ]
    rows = []
    steps = episode["steps"]
    for n, step in enumerate(steps, 1):
        rows.append(
            dict(
                decision=n,
                messages_sha256=step["messages_sha256"],
                observed=route_state(step["state"], controls),
                raw_reply=step["raw"]["content"],
                command=step["command"],
                action=step["action"],
                element=step["element"],
                parse_error=step["parse_error"],
                execution_error=step.get("execution_error"),
                next_decision=n + 1 if n < len(steps) else None,
                same_html_on_next_input=step["state"]["html"]
                == steps[n]["state"]["html"]
                if n < len(steps)
                else None,
            )
        )
    return dict(
        task_id=episode["task_id"],
        intent=episode["intent"],
        stop=episode["stop"],
        decisions=rows,
    )


def shared_time_example(table):
    """Validate the illustrative pair in each view before including it in prose."""
    rows = list(csv.DictReader(io.StringIO(table)))
    pair = []
    for name, prefix in (
        ("Philadelphia, PA", "Philadelphia Museum of Art,"),
        ("Philadelphia, Pennsylvania", "Bensalem,"),
    ):
        subset = [r for r in rows if r["query"] == name]
        if {r["map_view"] for r in subset} != {"default", "south"}:
            raise ValueError("Missing view in the shared-time example")
        for row in subset:
            if not row["destination"].startswith(prefix) or any(
                row[k] != subset[0][k]
                for k in ("osm_type", "osm_id", "distance_m", "duration_s", "time")
            ):
                raise ValueError("Place or time changed across views")
        pair.append(subset[0])
    a, b = pair
    if (
        a["time"] != b["time"]
        or a["osm_id"] == b["osm_id"]
        or a["duration_s"] == b["duration_s"]
    ):
        raise ValueError("Expected distinct routes with equal rounded times")
    hours, minutes = map(int, a["time"].split(":"))
    return (
        f"In both map views, “{a['query']}” selected the Philadelphia Museum of Art "
        f"({float(a['distance_m']) / 1000:.0f} km) and “{b['query']}” selected a point in Bensalem "
        f"({float(b['distance_m']) / 1000:.0f} km). Both routes displayed {hours} h {minutes} min. "
        "The time alone could not identify the destination.\n"
    )


def place_outputs(folder):
    baseline = json.loads((folder / "places.json").read_text())
    trials = [
        json.loads(line)
        for line in (folder / "place-controls.jsonl").read_text().splitlines()
    ]
    table = control_table(baseline, trials)
    return {
        **map_observations(baseline),
        "place-controls.csv": table,
        "map-observation.md": shared_time_example(table),
    }
