# Map sandbox

Use an isolated x86-64 Linux host, Docker with Compose, Git and the runner environment prepared in the README. Place all downloads and extracted data under `.scratch/images`. Retain the original [WebArena map release](https://zenodo.org/records/12636845) frontend and both images. The checks below use the MD5 values in the archival record. The frontend reads the same release templates as the policy harness.

```sh
mkdir -p .scratch/images
(
  cd .scratch/images
  for f in openstreetmap-website-db.tar.gz openstreetmap-website-web.tar.gz openstreetmap-website.tar.gz; do
    curl -fL -C - -o "$f" "https://zenodo.org/records/12636845/files/$f?download=1"
  done
  md5sum -c <<'SUMS'
a93ef4f0560d55234099a73137d5266d  openstreetmap-website-db.tar.gz
d3564d63255077ac7dcc05e5d42b5c00  openstreetmap-website-web.tar.gz
2f4423c7d4982246825fec3bd03ce9de  openstreetmap-website.tar.gz
SUMS
  docker load -i openstreetmap-website-db.tar.gz
  docker load -i openstreetmap-website-web.tar.gz
  tar xzf openstreetmap-website.tar.gz --no-same-owner
  while read -r url name sha; do
    curl -fL -C - -o "$name" "$url"
    echo "$sha  $name" | sha256sum -c -
    tar -tf "$name" >/dev/null
  done < ../../map_data.lock
  tar xf osm_dump.tar --no-same-owner
  gzip -t osm_dump/wikimedia-importance.sql.gz
)
```

Build the geocoder index from the regional data and Wikipedia importance file in the archive. The gateway serves routing, geocoding and tiles on the map's loopback origin.

```sh
docker network create --internal lite-map
docker run -d --name lite-geocoder --network lite-map --memory=5g --cpus=3 --shm-size=1g \
  -e THREADS=3 -e IMPORT_STYLE=extratags \
  -e PBF_PATH=/data/us-northeast-latest.osm.pbf \
  -e IMPORT_WIKIPEDIA=/data/wikimedia-importance.sql.gz \
  --volume="$PWD/.scratch/images/osm_dump:/data:ro" \
  mediagis/nominatim@sha256:d8b7f3b7b03549b1f0716b10cbf0148e48a0768e1bb9f4c4a180262dd2a20e3d /app/start.sh
python map_front.py
docker compose -f map.yaml up -d
docker compose -f map.yaml exec -T web bin/rails db:migrate
curl -fsS http://localhost:9003/ | grep '<title>OpenStreetMap</title>'
```

Once the frontend loads, test a real place search through the gateway. The rebuilt index can return status code 705 when the import date is absent.

```sh
curl -fsS 'http://localhost:9003/nominatim/search?q=Chatham%20University&format=json&limit=1' | python -c 'import json,sys; print(json.load(sys.stdin)[0]["display_name"])'
```

## Directions

Extract the verified regional routing archive once. Run the three mode-specific OSRM graphs using memory-mapped files. No backend port is published to the browser. The gateway directs each request to the corresponding graph.

```sh
mkdir -p .scratch/images/routes
tar xf .scratch/images/osrm_routing.tar --no-same-owner --no-same-permissions -C .scratch/images/routes
bash routes.sh
python check_routes.py
```

The browser check selects car, bike and foot at the same Pittsburgh coordinates, verifies the route for each mode and compares the rendered turn lists and durations.

## Rendered tiles

The tile archive contains a PostgreSQL 15 data directory under four parent directories. Extract the verified archive once into a new directory. The container can change ownership inside the database and cache mounts. Use these disposable benchmark directories only. The server runs on an internal network. Requests from the map reach it through the gateway.

```sh
mkdir .scratch/images/tiles
tar -xf .scratch/images/osm_tile_server.tar --strip-components=4 \
  --no-same-owner --no-same-permissions -C .scratch/images/tiles
bash tiles.sh
python check_tiles.py
```

Wait for the database, Apache and renderd before running `check_tiles.py`. It primes the empty cache, checks decoding on the default map and inspects the 256 × 256 tile at the center of the Pittsburgh campus view for multiple pixel values. The policy sees only WebRL HTML.

With the administrator site running, `python check_cross_site.py` verifies Lite 158 starts on the map and checks sign-in requirements in a diagnostic second tab.

The routing probe tests the released mode selectors for Lite 155, 158 and 159 on the content form, checking both the selected index and the path.

## Which Philadelphia?

Run the environment probe after the address index is ready. It uses the [OpenStreetMap contributors' data](https://www.openstreetmap.org/copyright) in the pinned local snapshots. All interactions use isolated browser contexts and local services.

```sh
python check_places.py --out .scratch/places.json
python verify.py --places-only
```

The first command collects fresh observations. The second verifies the [archived observations](results/environment/places.json), [routes](tables/place-routes.csv) and [summary](tables/place-checks.json), including coordinates, rounding to minutes, view order and geocoder bounds.

Lite 69 asks for driving time from Pittsburgh to Philadelphia. Four fresh contexts used the same query, engine, dimensions, longitude limits and zoom. In default, south, south, default order, the two default views selected the Village of Philadelphia in New York and both southern views selected Philadelphia in Philadelphia County. Only the village route matched the reference in minutes.

The time match is a literal check. The script also checks the first search result for Lite 15 and walking and driving times for Lite 3.

[Figure of view bounds and selected destinations](figures/route-view.svg). The bars show the actual south and north limits in the geocoder requests. Points are the returned latitudes. The script checks both repetitions of each selection before collapsing them into a single row. Route durations come from the recorded service response and displayed text.

## Explicit destination controls

The [control table](tables/place-controls.csv) covers every lookup, including empty results. The [observations](results/environment/place-controls.jsonl) record the first candidate's OpenStreetMap ID and bounds, typed query, coordinates, route and WebRL text for completed routes.

Repeat with a fresh directory. The first commands enter text into the directions form. Even a coordinate pair entered as text goes through the geocoder. The final command supplies the original exact endpoint pairs to the directions page, bypassing name lookup. It uses the same two starting map settings.

```sh
python control_places.py --out .scratch/names/1.jsonl "Philadelphia" "Philadelphia, PA" "Village of Philadelphia, NY"
python control_places.py --out .scratch/names/2.jsonl "Philadelphia, Philadelphia County, United States" "Village of Philadelphia, Jefferson County, New York"
python control_places.py --out .scratch/names/3.jsonl "Philadelphia, Pennsylvania" "City of Philadelphia, Pennsylvania" "Philadelphia, Philadelphia County, Pennsylvania"
python control_places.py --out .scratch/names/4.jsonl "39.9527237, -75.1635262" "44.154622, -75.708847"
python control_places.py --out .scratch/names/5.jsonl --fixed
cat .scratch/names/{1,2,3,4,5}.jsonl > .scratch/names/all.jsonl
python verify.py --places-only
```

Three seconds after each route appeared, the probe extracted the To field's `data-value` and route summary from the policy's WebRL representation.

“Village of Philadelphia, NY” selected the village in both views. “Philadelphia, PA” selected a museum in both, and “City of Philadelphia, Pennsylvania” returned no candidate. “Philadelphia, Philadelphia County, United States” produced different destinations. With fixed coordinates, route time for each endpoint pair stayed constant across views.
