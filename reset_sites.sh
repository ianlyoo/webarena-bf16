#!/usr/bin/env bash
# Each run has a separate writable layer and new database volumes.
set -euo pipefail
export INSTANCE=${1:?unique run id}
block=${2:?map, store or admin}
operation=${3:-start}
[[ $INSTANCE =~ ^[a-z][a-z0-9-]+$ ]]
root=$PWD/.scratch/instances/$INSTANCE
prefix=lite-$INSTANCE
compose=(docker compose -p "$prefix" -f map.yaml)
# The entry proxy is the only service on the default network.
if [[ $block == map && $operation == start && -n ${MAP_ENTRY_NETWORK:-} ]]; then
    [[ $MAP_ENTRY_NETWORK =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]]
    network=$(docker network inspect "$MAP_ENTRY_NETWORK" --format '{{.Name}} {{.Driver}} {{.Scope}} {{len .Containers}}')
    [[ "$network" == "$MAP_ENTRY_NETWORK bridge local 0" ]] || {
        echo "Choose an empty local bridge for the map entry proxy." >&2
        exit 1
    }
    map_compose() {
        printf '{"networks":{"default":{"external":true,"name":"%s"}}}\n' "$MAP_ENTRY_NETWORK" |
            docker compose -p "$prefix" -f map.yaml -f - "$@"
    }
    compose=(map_compose)
fi
export MAP_ROOT=$root/openstreetmap-website
static=(lite-geocoder lite-tiles lite-car lite-foot lite-bike)
case "$block" in
  map) sites=(shopping_admin wikipedia)
       services=("$prefix-db-1" "$prefix-web-1" "$prefix-entry-1" "${static[@]}")
       mib=16832 ;;
  store) sites=(gitlab reddit shopping); services=(); mib=10752 ;;
  admin) sites=(shopping_admin); services=(); mib=3072 ;;
  *) exit 2 ;;
esac
for site in "${sites[@]}"; do services+=("$prefix-$site"); done
if [[ $operation = stop ]]; then
    docker stop -t 90 "${services[@]}"
    exit
fi
receipt=$root/$block/reset.json
if [[ $operation = start ]]; then
    mkdir -p "$root"
    mkdir "$root/$block"
elif [[ $operation = resume ]]; then
    test -s "$receipt"
    shopt -s nullglob
    prior=("$root/$block"/resume-*.json)
    receipt=$root/$block/resume-$((1+${#prior[@]})).json
else
    exit 2
fi
# Fail before adding a second stack on a shared port or exceeding the host cap.
test -z "$(docker ps --format '{{.Names}}' | grep '^lite-' || true)"
test $((mib*1048576)) -le 18000000000
launch() {
    local key=${1^^}_IMAGE
    IMAGE=${!key:-} bash sites.sh "$1"
    python site_check.py "$1"
}
if [[ $operation = resume ]]; then
    # Joint tasks run on the same writable layers after the other group's turn.
    docker inspect "${services[@]}" | python -c '
import json,sys
expected = json.load(open(sys.argv[1]))["services"]
assert {r["instance"] for r in expected} == {r["Id"] for r in json.load(sys.stdin)}
' "$root/$block/reset.json"
    docker start "${services[@]}"
    if [[ $block = store ]]; then
        for ((n=0;n<160;n++)); do
            if [[ $(docker inspect -f '{{.State.Health.Status}}' "$prefix-gitlab") == healthy ]]; then break; fi
            sleep 3
        done
        test "$(docker inspect -f '{{.State.Health.Status}}' "$prefix-gitlab")" = healthy
        endpoints=(9001/ 8080/ 8082/)
    else
        # The task site is the administrator application. Storefront content can change.
        endpoints=(9003/ 8083/admin 8087/)
    fi
    for endpoint in "${endpoints[@]}"; do
        curl --retry 45 --retry-delay 2 --retry-connrefused -fsS -o /dev/null "http://localhost:$endpoint"
    done
else
    if [[ $block = map ]]; then
        archive=${MAP_ARCHIVE:-.scratch/images/openstreetmap-website.tar.gz}
        echo "2f4423c7d4982246825fec3bd03ce9de  $archive" | md5sum -c -
        tar xzf "$archive" -C "$root" --no-same-owner
        python map_front.py
        test -z "$(docker volume ls --filter "label=com.docker.compose.project=$prefix" -q)"
        docker start "${static[@]}"
        "${compose[@]}" up --pull never -d
        "${compose[@]}" exec -T web bin/rails db:migrate
    fi
    for site in "${sites[@]}"; do launch "$site"; done
fi
if [[ $block = map ]]; then
    python check_tiles.py
    python check_routes.py
    python - <<'PY'
from check_places import postcode, sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch()
    assert postcode(browser)
    browser.close()
PY
fi
docker inspect "${services[@]}" | python -c '
import json,sys,datetime,hashlib
rows=json.load(sys.stdin)
info=[]
for item in rows:
    assert item["State"]["Running"] and item["HostConfig"]["Memory"]>0
    info.append(dict(service=item["Name"].lstrip("/"),image=item["Image"],instance=item["Id"],
        created=item["Created"],started=item["State"]["StartedAt"],memory=item["HostConfig"]["Memory"],
        mounts=[dict(target=m["Destination"],writable=m["RW"],kind=m["Type"],
        source_sha256=hashlib.sha256(m["Source"].encode()).hexdigest()) for m in item["Mounts"]]))
assert sum(r["memory"] for r in info)<=18000000000
print(json.dumps(dict(run=sys.argv[1],block=sys.argv[2],services=info,ready_utc=datetime.datetime.now(datetime.timezone.utc).isoformat()),indent=2))
' "$INSTANCE" "$block" > "$receipt"
echo "READY $INSTANCE $block"
