#!/usr/bin/env bash
# Live run over the Condense sandbox Kafka cluster (Jalan A, ADR 0011), on the image the dashboard runs (deploy/CURRENT_TAG).
#   deploy/live.sh start [seed]   stop any earlier run, start a new one (new run id, consumers at the newest offset)
#   deploy/live.sh fleet [seed]   Path B (ADR 0012): only generator and relay on the host; inject, correct and naive run in Condense
#   deploy/live.sh stop           stop and remove the live containers (the dashboard keeps what it received)
#   deploy/live.sh status         containers, and the last log line of each role
# Host values from deploy/hos.env (not tracked): KALIS_KAFKA_ENV_FILE (Kafka login, mode 0600), KALIS_ENV_FILE (ingest
# token), KALIS_NETWORK. Logins reach the containers as environment only and are never printed.
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck disable=SC1091
. ./hos.env
: "${KALIS_KAFKA_ENV_FILE:?}" "${KALIS_ENV_FILE:?}" "${KALIS_NETWORK:?}"
KALIS_TAG=$(cat CURRENT_TAG)
KALIS_RUN=${KALIS_RUN:-$(date -u +%Y%m%d%H%M)}
KALIS_SEED=${2:-1}
export KALIS_KAFKA_ENV_FILE KALIS_ENV_FILE KALIS_NETWORK KALIS_TAG KALIS_RUN KALIS_SEED
DC="docker compose -f live.yaml"
ROLES="generator inject correct naive relay"

case "${1:-}" in
  start)
    docker image inspect "kalis:$KALIS_TAG" >/dev/null || { echo "image kalis:$KALIS_TAG missing: run deploy/deploy.sh first"; exit 1; }
    $DC down --remove-orphans >/dev/null 2>&1 || true
    $DC up -d
    echo "live run $KALIS_RUN seed $KALIS_SEED on kalis:$KALIS_TAG" ;;
  fleet)
    docker image inspect "kalis:$KALIS_TAG" >/dev/null || { echo "image kalis:$KALIS_TAG missing: run deploy/deploy.sh first"; exit 1; }
    $DC down --remove-orphans >/dev/null 2>&1 || true
    $DC up -d kalis-live-generator kalis-live-relay
    echo "fleet run $KALIS_RUN seed $KALIS_SEED on kalis:$KALIS_TAG (transforms in Condense)" ;;
  stop)
    $DC down --remove-orphans ;;
  status)
    for r in $ROLES; do
      c=kalis-live-$r
      st=$(docker inspect -f '{{.State.Status}} exit={{.State.ExitCode}}' "$c" 2>/dev/null || echo absent)
      echo "$c: $st | $(docker logs --tail 1 "$c" 2>&1 | cut -c1-160)"
    done ;;
  *) sed -n 2,8p "$0"; exit 2 ;;
esac
