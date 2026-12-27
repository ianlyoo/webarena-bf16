#!/usr/bin/env bash
# Start the three archived mode-specific routing graphs on the internal map network.
set -euo pipefail
root=${ROUTE_ROOT:-"$PWD/.scratch/images/routes"}
image=${ROUTE_IMAGE:-ghcr.io/project-osrm/osrm-backend@sha256:b1ca5d72da456e82f81b8732a095c2357b00710099efa844040d1eb40b4b5386}
for mode in car bike foot; do
  name=lite-$mode
  test -s "$root/$mode/us-northeast-latest.osrm.mldgr"
  if docker container inspect "$name" >/dev/null 2>&1; then
    docker start "$name"
  else
    docker run -d --name "$name" --memory=960m --cpus=2 --network lite-map \
       -v "$root/$mode:/data:ro" "$image" \
       osrm-routed --mmap --threads 2 --algorithm mld /data/us-northeast-latest.osrm
  fi
  docker inspect --format '{{.Name}} {{.Image}} {{.HostConfig.Memory}}' "$name"
done
