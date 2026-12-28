#!/usr/bin/env bash
# Run these sandbox sites on an isolated x86-64 Linux machine. Bind only to loopback.
set -euo pipefail
site=${1:?site name}
name=lite-$site
if [[ "$site" == shopping_admin && "${FRESH_ADMIN:-0}" == 1 ]]; then
    name=lite-shopping_admin-isolated
fi
case "$site" in
  shopping)
    port=8082; inside=80; memory=3072m
    ref=am1n3e/webarena-verified-shopping@sha256:3e8cb9b945ea9b1c94ab26dba53e8d12dd0406abbf4bf686fd3bb2b6a5908feb ;;
  gitlab)
    port=9001; inside=9001; memory=6144m
    ref=am1n3e/webarena-verified-gitlab@sha256:673ba94d757c5b3f4bb55751ad8b745a33bad2b987349322403cbc41035a92e0 ;;
  shopping_admin)
    port=8083; inside=80; memory=3072m; ref=shopping_admin_final_0719:latest ;;
  reddit)
    port=8080; inside=80; memory=1536m; ref=postmill-populated-exposed-withimg:latest ;;
  wikipedia)
    port=8087; inside=80; memory=768m
    ref=ghcr.io/kiwix/kiwix-serve@sha256:aa34c07de00da49e4fb6709195a579b35fba18e0ba81b731c2442307dda3328b
    archive=wikipedia_en_all_maxi_2022-05.zim
    zim=${WIKI_DIR:-$PWD/.scratch/images}/$archive
    test -s "$zim" ;;
  *) echo "Unknown site" >&2; exit 2 ;;
esac
if [[ -n "${INSTANCE:-}" ]]; then
    name=lite-$INSTANCE-$site
    if docker container inspect "$name" >/dev/null 2>&1; then
        echo "Instance already exists" >&2
        exit 1
    fi
fi
if docker container inspect "$name" >/dev/null 2>&1; then
    docker start "$name"
else
    opts=()
    args=()
    case "$site" in
        gitlab) opts+=(--shm-size 2g -e WA_ENV_CTRL_EXTERNAL_SITE_URL=http://localhost:9001) ;;
        shopping) opts+=(-e WA_ENV_CTRL_EXTERNAL_SITE_URL=http://localhost:8082) ;;
        wikipedia) opts+=(-v "$zim:/data/$archive:ro"); args+=("$archive") ;;
    esac
    docker run -d --name "$name" --memory="$memory" --cpus=4 -p "127.0.0.1:$port:$inside" "${opts[@]}" "${IMAGE:-$ref}" "${args[@]}"
fi
case "$site" in
    reddit)
        # The web process starts before the archived PostgreSQL state has recovered.
        for ((attempt=0;attempt<100;attempt++)); do
            if docker exec -u postgres "$name" pg_isready -q; then break; fi
            sleep 3
        done
        docker exec -u postgres "$name" pg_isready ;;
    gitlab)
        # The sign-in page can briefly respond while reconfiguration replaces Puma.
        for ((attempt=0;attempt<120;attempt++)); do
            status=$(docker inspect --format '{{.State.Status}} {{.State.Health.Status}}' "$name")
            case "$status" in
                "running healthy") break ;;
                "running starting"|"running unhealthy") sleep 5 ;;
                *) echo "$status" >&2; exit 1 ;;
            esac
        done
        [[ "$status" == "running healthy" ]] || { echo "$status" >&2; exit 1; } ;;
    shopping|shopping_admin)
        for ((attempt=0;attempt<60;attempt++)); do
            if docker exec "$name" mysqladmin ping --silent 2>/dev/null; then break; fi
            sleep 2
        done
        magento=(docker exec "$name" php /var/www/magento2/bin/magento)
        "${magento[@]}" setup:store-config:set --base-url="http://localhost:$port/"
        "${magento[@]}" config:set web/secure/base_url "http://localhost:$port/"
        if [[ "$site" == shopping_admin ]]; then
            "${magento[@]}" config:set admin/security/password_is_forced 0
            "${magento[@]}" config:set admin/security/password_lifetime 0
        fi
        "${magento[@]}" cache:flush ;;
esac
docker inspect --format '{{.Name}} {{.Image}} {{.HostConfig.Memory}}' "$name"
