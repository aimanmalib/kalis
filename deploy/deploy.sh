#!/usr/bin/env bash
# Deploy the Kalis dashboard (MODE=web) as one container behind the host's reverse proxy.
#   deploy/deploy.sh             build HEAD from a clean `git archive`, start it, install the route, check the public URL
#   deploy/deploy.sh --rollback  start the previous image again (kept alive by the stopped `kalis-undur` container)
#   deploy/deploy.sh --status    container, current and previous tags, rollback image, public health code
#
# Host values come from deploy/hos.env (not tracked):
#   KALIS_ENV_FILE    file with KALIS_INGEST_TOKEN=... (mode 0600; reaches the container as environment only)
#   KALIS_NETWORK     the proxy's Docker network        KALIS_DOMAIN     public host name
#   PROXY_CONTAINER   reverse proxy container           PROXY_DYNAMIC_DIR its dynamic configuration folder
#   CERT_RESOLVER     certificate resolver name         BUILD_CMD        image builder taking `docker build` arguments
#   MIN_FREE_GB       stop when / has less free space than this
set -euo pipefail
cd "$(dirname "$0")"
[ -r hos.env ] || { echo "deploy/hos.env missing (see the variable list at the top of this file)"; exit 1; }
# shellcheck disable=SC1091
. ./hos.env
: "${KALIS_ENV_FILE:?}" "${KALIS_NETWORK:?}" "${KALIS_DOMAIN:?}" "${PROXY_CONTAINER:?}" "${PROXY_DYNAMIC_DIR:?}" "${CERT_RESOLVER:?}"
BUILD_CMD=${BUILD_CMD:-docker build}
MIN_FREE_GB=${MIN_FREE_GB:-20}
export KALIS_ENV_FILE KALIS_NETWORK
DC="docker compose -f compose.yaml"
URL="https://$KALIS_DOMAIN"
NAME=kalis-web
HOLDER=kalis-undur

public_code() { curl -s -m 20 -o /dev/null -w '%{http_code}' "$URL${1:-/api/health}" || true; }

# The certificate uses the HTTP-01 challenge: a name that does not resolve fails it for every name on the router.
need_dns() { getent ahosts "$KALIS_DOMAIN" >/dev/null || { echo "$KALIS_DOMAIN does not resolve: nothing was changed"; exit 1; }; }

keep_previous() {  # $1 = image ID of the container being replaced; hold it in a stopped container for --rollback
  local prev id=${1:-}
  prev=$(cat PREVIOUS_TAG 2>/dev/null) || { echo "first deploy: no rollback image yet"; return 0; }
  [ -n "$id" ] || id=$(docker image inspect -f '{{.Id}}' "kalis:$prev" 2>/dev/null) || id=""
  [ -n "$id" ] || { echo "WARNING: image kalis:$prev not found, --rollback will fail" >&2; return 1; }
  docker rm -f "$HOLDER" >/dev/null 2>&1 || true
  docker tag "$id" "kalis:$prev"
  docker create --name "$HOLDER" --network none --restart no --label "kalis.tag=$prev" "kalis:$prev" >/dev/null
  echo "rollback image held: kalis:$prev"
}

case "${1:-}" in
  --status)
    $DC ps
    echo "current $(cat CURRENT_TAG 2>/dev/null || echo -) / previous $(cat PREVIOUS_TAG 2>/dev/null || echo -)"
    docker inspect -f 'rollback holder: {{index .Config.Labels "kalis.tag"}}' "$HOLDER" 2>/dev/null || echo "rollback holder: none"
    echo "public / $(public_code /) /about $(public_code /about) /api/health $(public_code)"
    exit 0 ;;
  --rollback)
    need_dns
    TAG=$(cat PREVIOUS_TAG 2>/dev/null) || { echo "no PREVIOUS_TAG: nothing to roll back to"; exit 1; }
    if ! docker image inspect "kalis:$TAG" >/dev/null 2>&1; then
      id=$(docker inspect -f '{{.Image}}' "$HOLDER" 2>/dev/null) || { echo "image kalis:$TAG is gone"; exit 1; }
      docker tag "$id" "kalis:$TAG"
    fi
    [ -r CURRENT_TAG ] && cp CURRENT_TAG PREVIOUS_TAG ;;
  "")
    need_dns
    [ -z "$(git -C .. status --porcelain)" ] || { echo "working tree not clean: commit first (the image is built from HEAD)"; exit 1; }
    free=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
    [ "$free" -ge "$MIN_FREE_GB" ] || { echo "less than $MIN_FREE_GB GB free on /: stopping"; exit 1; }
    TAG=$(git -C .. rev-parse --short HEAD)-$(date -u +%Y%m%d%H%M)
    ctx=$(mktemp -d); trap 'rm -rf "$ctx"' EXIT
    git -C .. archive HEAD | tar -x -C "$ctx"   # untracked and ignored files never reach the image
    $BUILD_CMD -t "kalis:$TAG" "$ctx"
    [ -r CURRENT_TAG ] && cp CURRENT_TAG PREVIOUS_TAG ;;
  *) echo "usage: deploy.sh [--rollback|--status]"; exit 2 ;;
esac

old_id=$(docker inspect -f '{{.Image}}' "$NAME" 2>/dev/null || true)
docker volume create kalis-state >/dev/null   # external in compose.yaml, so `compose down -v` keeps the snapshot
KALIS_TAG=$TAG $DC up -d --force-recreate "$NAME"
echo "$TAG" > CURRENT_TAG

route=$(mktemp)
sed -e "s|@DOMAIN@|$KALIS_DOMAIN|g" -e "s|@CERT_RESOLVER@|$CERT_RESOLVER|g" traefik.yaml.tmpl > "$route"
docker cp "$route" "$PROXY_CONTAINER:$PROXY_DYNAMIC_DIR/kalis.yaml"; rm -f "$route"

for _ in $(seq 30); do [ "$(docker inspect -f '{{.State.Health.Status}}' "$NAME")" = healthy ] && break; sleep 3; done
held=0; keep_previous "$old_id" || held=1

# Keep only this project's current and previous images; the disk is shared with other projects.
docker images kalis --format '{{.Tag}}' | grep -vxF -e "$TAG" -e "$(cat PREVIOUS_TAG 2>/dev/null || echo -)" \
  | sed 's/^/kalis:/' | xargs -r docker rmi >/dev/null 2>&1 || true

# A new route or certificate takes a moment: wait and retry before calling it a failure.
code=000
for _ in $(seq 8); do code=$(public_code); [ "$code" = 200 ] && break; sleep 10; done
echo "tag $TAG / public /api/health $code"
[ "$code" = 200 ] || { echo "public health is not 200: check the route and certificate; undo with deploy/deploy.sh --rollback"; exit 1; }
[ "$held" = 0 ] || { echo "live, but no rollback image is held (warning above)"; exit 1; }
