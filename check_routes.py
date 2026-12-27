"""Exercise the three map routing backends through the same UI and network policy as the runner."""

from playwright.sync_api import sync_playwright
from study import URLS, restrict


def check_routes():
    with sync_playwright() as runner:
        browser = runner.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 720})
        context.route("**/*", restrict)
        page = context.new_page()
        page.on("pageerror", lambda error: print("Browser error", str(error)[:140]))
        seconds = {}
        for mode in ("car", "bike", "foot"):
            route = "40.4436,-79.9498;40.4446,-79.9432"
            url = f"{URLS['MAP']}/directions?engine=fossgis_osrm_{mode}&route={route}"
            with page.expect_response(
                f"**/osrm/{mode}/route/**", timeout=25000
            ) as received:
                page.goto(url)
            data = received.value.json()
            assert data["code"] == "Ok" and data["routes"][0]["legs"][0]["steps"]
            seconds[mode] = data["routes"][0]["duration"]
            page.locator("#sidebar_content table tr").first.wait_for(timeout=12000)
            print(
                mode, page.locator("#sidebar_content p").first.inner_text(), flush=True
            )
        assert 0 < seconds["car"] < seconds["bike"] < seconds["foot"]
        context.close()
        browser.close()


if __name__ == "__main__":
    check_routes()
