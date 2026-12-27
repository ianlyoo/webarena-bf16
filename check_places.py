"""Scripted map observations in separate contexts. No policy or external judge is involved."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

from prepare import REV
from study import URLS, restrict, tasks

VIEWPORT = {"width": 1280, "height": 720}
SOUTH = "#map=7/40.44/-75.10254"


def context_for(browser):
    context = browser.new_context(viewport=VIEWPORT)
    context.route("**/*", restrict)
    return context


def postcode(browser):
    context = context_for(browser)
    try:
        page = context.new_page()
        page.goto(
            URLS["MAP"] + "/search?query=Chatham%20University#map=12/40.44/-79.94",
            wait_until="domcontentloaded",
        )
        results = page.locator("li.search_results_entry").filter(
            has_text="Chatham University"
        )
        results.first.wait_for(timeout=60000)
        return results.all_inner_texts()
    finally:
        context.close()


class EmptyLookup(Exception):
    """The geocoder produced no candidate for a typed query."""


def route(browser, start, end, mode, view, *, capture=None):
    context = context_for(browser)
    try:
        page = context.new_page()
        page.goto(
            f"{URLS['MAP']}/directions?engine=fossgis_osrm_{mode}{view}",
            wait_until="domcontentloaded",
        )
        menu = page.locator("div#content select.routing_engines")
        menu.locator("option").first.wait_for(state="attached")
        fields = []
        with page.expect_response(
            f"**/osrm/{mode}/route/**", timeout=60000
        ) as received:
            for key, query in (("from", start), ("to", end)):
                selector = f'div#content input[name="route_{key}"]'
                field = page.locator(selector)
                field.fill(query)
                with page.expect_response(
                    "**/nominatim/search?**", timeout=40000
                ) as geo:
                    field.press("Tab")
                response = geo.value
                candidates = response.json()
                args = parse_qs(urlsplit(response.url).query)
                assert args["q"] == [query]
                if capture is not None:
                    capture.lookup(key, query, args["viewbox"][0], candidates)
                if not candidates:
                    raise EmptyLookup(key)
                first = candidates[0]
                page.wait_for_function(
                    "x => document.querySelector(x[0]).value === x[1]",
                    arg=[selector, first["display_name"]],
                )
                fields.append(
                    {
                        "query": query,
                        "bounds": args["viewbox"][0],
                        "label": field.input_value(),
                        "lat": first["lat"],
                        "lon": first["lon"],
                    }
                )
        result = received.value.json()
        assert result["code"] == "Ok" and result["routes"][0]["legs"][0]["steps"]
        page.locator("#sidebar_content table tr").first.wait_for()
        summary = page.locator("#sidebar_content p").first.inner_text()
        if capture is not None:
            capture.observe(page)
        print(view or "default", mode, fields[1]["label"], summary, flush=True)
        return {
            "fragment": view,
            "mode": mode,
            "mode_index": menu.evaluate("el=>el.selectedIndex"),
            "fields": fields,
            "request_path": urlsplit(received.value.url).path,
            "distance_m": result["routes"][0]["distance"],
            "duration_s": result["routes"][0]["duration"],
            "display": summary,
        }
    finally:
        context.close()


def probe():
    with sync_playwright() as runner:
        browser = runner.chromium.launch()
        try:
            observations = {
                "kind": "environment_probe",
                "at_utc": datetime.now(UTC).isoformat(),
                "browser": browser.version,
                "harness": REV,
                "viewport": VIEWPORT,
                "references": {
                    "15": tasks[15]["eval"]["reference_answers"]["must_include"],
                    **{
                        str(i): tasks[i]["eval"]["reference_answers"]["fuzzy_match"]
                        for i in (3, 69)
                    },
                },
                "search_15": postcode(browser),
                "routes_3": [
                    route(
                        browser,
                        "Randyland",
                        "Carnegie Mellon University",
                        mode,
                        "#map=8/40.44/-79.94",
                    )
                    for mode in ("car", "foot")
                ],
                "routes_69": [
                    route(browser, "Pittsburgh", "Philadelphia", "car", view)
                    for view in ("", SOUTH, SOUTH, "")
                ],
            }
            return observations
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit("Probe output already exists")
    data = probe()
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("x") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
