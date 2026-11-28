#!/usr/bin/env bash
# KALIS-UPTIME: public check of the Kalis dashboard, run from cron every 5 minutes.
#   - GET each path in config/web.json uptime.paths through the public URL.
#   - Data freshness (ADR 0018): every stream in uptime.fresh_streams posted to the dashboard within uptime.fresh_s seconds
#     (last_post on uptime.fresh_path). A frozen map answers 200, so a dead live run is caught here, not by the page check.
#   - uptime.fail_after failed runs in a row = one warning; recovery = one info line; each text at most once per UTC day.
#   - After uptime.until (UTC date) the job saves a copy of the crontab and removes its own KALIS-UPTIME line.
# Host values from deploy/hos.env (KALIS_DOMAIN, NOTIFY_CMD). State: deploy/.uptime-state (not tracked).
# Test overrides: UPTIME_URL, UPTIME_STATE, UPTIME_NOTIFY, UPTIME_NOW (epoch seconds), UPTIME_NO_CRONTAB=1.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[ -r "$ROOT/deploy/hos.env" ] && . "$ROOT/deploy/hos.env"
URL=${UPTIME_URL:-https://${KALIS_DOMAIN:-kalis.sasateguh.com}}
STATE=${UPTIME_STATE:-$ROOT/deploy/.uptime-state}
NOTIFY=${UPTIME_NOTIFY:-${NOTIFY_CMD:-}}
NOW=${UPTIME_NOW:-$(date +%s)}
DAY=$(date -u -d "@$NOW" +%F)
cfg() { /usr/bin/python3 -c 'import json,sys; v=json.load(open(sys.argv[1]))["uptime"][sys.argv[2]]; print(" ".join(v) if isinstance(v,list) else v)' "$ROOT/config/web.json" "$1"; }
PATHS=$(cfg paths); FAIL_AFTER=$(cfg fail_after); UNTIL=$(cfg until)
FRESH_PATH=$(cfg fresh_path); FRESH_STREAMS=$(cfg fresh_streams); FRESH_S=$(cfg fresh_s)

if [[ "$DAY" > "$UNTIL" ]]; then
  if [ -z "${UPTIME_NO_CRONTAB:-}" ] && crontab -l 2>/dev/null | grep -q 'KALIS-UPTIME'; then
    copy="$HOME/.config/kalis/crontab-before-uptime-removal"
    crontab -l > "$copy" && [ -s "$copy" ] && grep -v 'KALIS-UPTIME' "$copy" | crontab - && echo "KALIS-UPTIME removed (copy: $copy)"
  fi
  echo "uptime watch ended on $UNTIL"; exit 0
fi

prev=up; fails=0; fprev=fresh; ffails=0
[ -f "$STATE" ] && read -r prev fails fprev ffails < <(head -1 "$STATE")
[[ "${fails:-}" =~ ^[0-9]+$ ]] || fails=0
[[ "${ffails:-}" =~ ^[0-9]+$ ]] || ffails=0
[ "${fprev:-}" = stale ] || fprev=fresh
sent=$(grep "^sent $DAY " "$STATE" 2>/dev/null || true)

send() {  # $1 text, $2 level
  local h; h=$(printf '%s' "$1" | md5sum | cut -c1-16)
  grep -q " $h\$" <<< "$sent" && return 0
  sent=$(printf '%s\nsent %s %s' "$sent" "$DAY" "$h")
  [ -n "$NOTIFY" ] && "$NOTIFY" "$1" "$2" >/dev/null 2>&1
  return 0
}

bad=""
for p in $PATHS; do
  c=$(curl -s -o /dev/null -w '%{http_code}' -m 25 -A "KalisUptime/1 (+$URL/about)" "$URL$p" || true)
  [ "${c:-000}" = 200 ] || bad="$bad $p=${c:-000}"
done

if [ -z "$bad" ]; then
  [ "$prev" = down ] && send "configure: Kalis dashboard ($URL) is back: every checked page answers 200. Nothing to do." info
  prev=up; fails=0
else
  fails=$((fails + 1))
  if [ "$fails" -ge "$FAIL_AFTER" ] && [ "$prev" = up ]; then
    send "configure: Kalis dashboard ($URL) failed $fails checks in a row:$bad. Judges may see an error; the builder session restarts it with deploy/deploy.sh --rollback or a new deploy." warn
    prev=down
  fi
fi
# Freshness: oldest last_post (epoch ms) among the streams; missing, null or unreadable = stale. Skipped while pages fail
# (that warning already went out).
age=skip
[ -z "$bad" ] && age=$(curl -s -m 25 -A "KalisUptime/1 (+$URL/about)" "$URL$FRESH_PATH" 2>/dev/null | /usr/bin/python3 -c '
import json, sys
now_ms, streams = int(sys.argv[1]) * 1000, sys.argv[2].split()
try:
    last = json.load(sys.stdin)["last_post"]
    print(max((now_ms - int(last[s])) // 1000 for s in streams))
except Exception:
    print("none")' "$NOW" "$FRESH_STREAMS")
if [ "$age" = skip ]; then
  :
elif [[ "$age" =~ ^-?[0-9]+$ ]] && [ "$age" -lt "$FRESH_S" ]; then
  [ "$fprev" = stale ] && send "configure: Kalis live data is flowing again: every stream posted within ${FRESH_S} s. Nothing to do." info
  fprev=fresh; ffails=0
else
  ffails=$((ffails + 1))
  if [ "$ffails" -ge "$FAIL_AFTER" ] && [ "$fprev" = fresh ]; then
    send "configure: Kalis dashboard ($URL) shows a frozen map: newest data is ${age} s old (limit ${FRESH_S} s). The live run stopped; the builder session restarts it with deploy/live.sh start (or fleet after the Condense install)." warn
    fprev=stale
  fi
fi
{ echo "$prev $fails $fprev $ffails"; grep . <<< "$sent" || true; } > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
exit 0
