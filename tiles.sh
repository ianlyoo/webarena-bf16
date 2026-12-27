#!/usr/bin/env bash
# Use the PostgreSQL volume and tile cache extracted from the regional archive.
set -euo pipefail
root=${TILE_ROOT:-"$PWD/.scratch/images/tiles"}
image=${TILE_IMAGE:-overv/openstreetmap-tile-server@sha256:8685e981fd97616995a61ecde194077942e29238ff5a5ef3ee742e6c70d5d7c3}
data=$root/osm-data/_data
cache=$root/osm-tiles/_data
if docker container inspect lite-tiles >/dev/null 2>&1; then
    docker start lite-tiles
else
    test -f "$data/planet-import-complete"
    test "$(cat "$data/postgres/PG_VERSION")" = "15"
    mkdir -p "$cache"
    docker run -d --name lite-tiles --memory=2g --cpus=2 --shm-size=512m \
        --network lite-map -e THREADS=2 \
        --mount "type=bind,src=$data,dst=/data/database" \
        --mount "type=bind,src=$cache,dst=/data/tiles" "$image" run
fi
docker inspect --format '{{.Name}} {{.Image}} {{.HostConfig.Memory}}' lite-tiles
