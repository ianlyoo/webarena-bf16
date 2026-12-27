"""Read-only place-name controls using the original route form and observation handler."""

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout

from check_places import EmptyLookup, SOUTH, VIEWPORT, context_for, route
from prepare import REV, ROOT
from study import ScriptBrowserEnv, URLS, safe


class Capture:
    def __init__(self, query, fragment):
        self.record = {
            "kind": "place_control",
            "harness": REV,
            "viewport": VIEWPORT,
            "started_utc": datetime.now(UTC).isoformat(),
            "fragment": fragment,
            "query": query,
            "lookups": [],
            "status": "started",
        }

    def lookup(self, key, query, bounds, candidates):
        selected = None
        if candidates:
            selected = {
                k: candidates[0].get(k)
                for k in (
                    "osm_type",
                    "osm_id",
                    "class",
                    "type",
                    "display_name",
                    "lat",
                    "lon",
                )
            }
        self.record["lookups"].append(
            {
                "field": key,
                "query": query,
                "bounds": bounds,
                "count": len(candidates),
                "first": selected,
            }
        )

    def observe(self, page):
        # The rendered route and both resolved labels already exist at this point.
        env = ScriptBrowserEnv(
            observation_type="webrl",
            current_viewport_only=True,
            viewport_size=VIEWPORT,
            sleep_after_execution=3.0,
        )
        page.wait_for_timeout(int(env.sleep_after_execution * 1000))
        self.record["observation_utc"] = datetime.now(UTC).isoformat()
        self.record["webrl"] = safe(
            env.observation_handler.get_observation(page)["text"]
        )


def fixed_route(browser, query, view, capture):
    """Bypass name resolution and send the two original coordinate pairs to the route form."""
    context = context_for(browser)
    try:
        page = context.new_page()
        with page.expect_response("**/osrm/car/route/**", timeout=60000) as received:
            page.goto(
                URLS["MAP"]
                + "/directions?engine=fossgis_osrm_car&route="
                + query
                + view,
                wait_until="domcontentloaded",
            )
        result = received.value.json()["routes"][0]
        page.locator("#sidebar_content table tr").first.wait_for()
        fields = []
        for key, pair in zip(("from", "to"), query.split(";")):
            lat, lon = pair.split(",")
            label = page.locator(f'div#content input[name="route_{key}"]').input_value()
            fields.append(
                {"label": label, "lat": lat, "lon": lon, "bounds": None, "query": pair}
            )
        summary = page.locator("#sidebar_content p").first.inner_text()
        capture.observe(page)
        return {
            "mode": "car",
            "mode_index": page.locator("div#content select.routing_engines").evaluate(
                "el=>el.selectedIndex"
            ),
            "request_path": urlsplit(received.value.url).path,
            "fragment": view,
            "fields": fields,
            "display": summary,
            "duration_s": result["duration"],
            "distance_m": result["distance"],
        }
    finally:
        context.close()


def run(dest, queries, fixed):
    if fixed:
        probes = json.loads((ROOT / "results/environment/places.json").read_text())
        queries = [
            ";".join(f"{p['lat']},{p['lon']}" for p in case["fields"])
            for case in probes["routes_69"][:2]
        ]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x") as stream, sync_playwright() as runner:
        browser = runner.chromium.launch()
        try:
            for query in queries:
                for view in ("", SOUTH):
                    c = Capture(query, view)
                    c.record["browser"] = browser.version
                    try:
                        c.record["route"] = (
                            fixed_route(browser, query, view, c)
                            if fixed
                            else route(
                                browser, "Pittsburgh", query, "car", view, capture=c
                            )
                        )
                        c.record["status"] = "routed"
                    except EmptyLookup as error:
                        c.record["status"] = "empty_" + str(error)
                    except BrowserTimeout:
                        c.record["status"] = "browser_timeout"
                    except Exception as error:
                        c.record["status"] = type(error).__name__
                        raise
                    finally:
                        stream.write(json.dumps(c.record, ensure_ascii=False) + "\n")
                        stream.flush()
                        print(
                            "Attempt",
                            query,
                            view or "default",
                            c.record["status"],
                            flush=True,
                        )
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fixed", action="store_true")
    parser.add_argument("queries", nargs="*")
    args = parser.parse_args()
    if bool(args.queries) == args.fixed:
        parser.error("Specify destination strings or --fixed")
    run(args.out, args.queries, args.fixed)
