"""Check that the browser decodes a local, nonuniform map tile at the center of the campus."""

from playwright.sync_api import sync_playwright
from study import URLS, restrict


def check():
    with sync_playwright() as runner:
        browser = runner.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 720})
        context.route("**/*", restrict)
        page = context.new_page()
        # The regional archive has a database but no pre-rendered tile cache.
        # Render the ordinary start page before the runner's first navigation.
        page.goto(URLS["MAP"], wait_until="domcontentloaded")
        loaded = page.wait_for_function(
            """() => {
                const tiles = [...document.querySelectorAll('#map img.leaflet-tile')];
                return tiles.every(img => img.src.startsWith(location.origin+'/tile/') &&
                    img.complete && img.naturalWidth === 256 && img.naturalHeight === 256)
                    && tiles.length;
            }""",
            timeout=180000,
        )
        print(
            "Decoded local tiles on the default view", loaded.json_value(), flush=True
        )
        page.goto(
            URLS["MAP"] + "/#map=14/40.4446/-79.9432", wait_until="domcontentloaded"
        )
        tile = page.wait_for_function(
            """() => {
                const map = document.querySelector('#map.leaflet-container');
                if (!map) return false;
                const b = map.getBoundingClientRect();
                if (!b.width || !b.height) return false;
                const x = b.left+b.width/2, y = b.top+b.height/2;
                return [...map.querySelectorAll('img.leaflet-tile')].find(img => {
                    const rect = img.getBoundingClientRect();
                    return img.src.startsWith(location.origin+'/tile/14/') &&
                        img.complete && img.naturalWidth === 256 && img.naturalHeight === 256 &&
                        rect.left <= x && x < rect.right && rect.top <= y && y < rect.bottom;
                }) || false;
            }""",
            timeout=90000,
        )
        path, colors = tile.evaluate(
            """img => {
                const canvas = document.createElement('canvas');
                canvas.width = canvas.height = 256;
                const ctx = canvas.getContext('2d');
                ctx.drawImage(img, 0, 0);
                const pixels = ctx.getImageData(0, 0, 256, 256).data;
                return [new URL(img.src).pathname, new Set(new Uint32Array(pixels.buffer)).size];
            }"""
        )
        assert colors > 1, (path, "uniform tile")
        print("Local campus tile", path, "distinct pixel values", colors)
        context.close()
        browser.close()


if __name__ == "__main__":
    check()
