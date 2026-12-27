"""Configure the archived map frontend with the release templates and local services."""

import os
from pathlib import Path
import re
import subprocess
from prepare import REV, SOURCE


def template(name):
    path = "WebAgent-R1/WebArena-Env-Setup/openstreetmap-templates/"
    return subprocess.check_output(
        ["git", "-C", SOURCE, "show", REV + ":" + path + name], text=True
    )


if __name__ == "__main__":
    root = Path(os.getenv("MAP_ROOT", ".scratch/images/openstreetmap-website"))
    settings = root / "config/settings.yml"
    body = settings.read_text()
    for key, value in {
        "nominatim_url": "http://lite-geocoder:8080/",
        "fossgis_osrm_url": "http://localhost:9003/osrm/",
    }.items():
        body, count = re.subn("^" + key + ":.*$", f'{key}: "{value}"', body, flags=re.M)
        assert count == 1
    settings.write_text(body)
    js = root / "app/assets/javascripts"
    # Rails resolves names on the private container network. JS uses the same origin as the page.
    osm = js / "osm.js.erb"
    osm.write_text(
        osm.read_text().replace(
            "<%= Settings.nominatim_url.to_json %>", '"/nominatim/"'
        )
    )
    routing = template("fossgis_osrm.js")
    for mode in ("Car", "Bike", "Foot"):
        routing = routing.replace(f"__OSM{mode}Suffix__", mode.lower())
    (js / "index/directions/fossgis_osrm.js").write_text(routing)
    tiles = template("leaflet.osm.js").replace(
        "https://tile.openstreetmap.org/", "/tile/"
    )
    (root / "vendor/assets/leaflet/leaflet.osm.js").write_text(tiles)
