# ADR 0010: Deploy of the dashboard

Status: accepted, 28 Nov 2026 MYT (build window, deploy slice).

## Context

PRD 4.11 asks for `deploy/` (compose, `deploy.sh --status|--rollback`, a proxy template with `compress`), HTML sent with
`Cache-Control: no-transform`, a strict CSP, a dashboard container at 0.5 CPU and a `KALIS-UPTIME` cron (5 min, two failures
= warning, removed 10 Dec 2026). It leaves open how the token reaches the container, where the snapshot lives, how the
rollback image survives image cleanup, and what a link preview shows.

## Decision

1. **One container `kalis-web`** on the host's proxy network, no published port, read-only root, `/tmp` in memory, 0.5 CPU,
   768 MB. Names carry the `kalis-` prefix because service names on the shared network are visible to every project.
2. **Image from a clean `git archive HEAD`** through the host image builder; the deploy refuses a dirty tree and stops below
   20 GB free on `/`. The replaced image is held by a stopped `kalis-undur` container so host image pruning cannot remove the
   rollback target; only this project's current and previous tags are kept.
3. **Ingest token** lives in a 0600 host file named by `KALIS_ENV_FILE` (`KALIS_INGEST_TOKEN=...`) and reaches the container as
   environment only. Host values sit in `deploy/hos.env`, ignored by git.
4. **Snapshot** in the external volume `kalis-state` mounted at `/data` (`KALIS_STATE_DIR`), so a redeploy or
   `compose down -v` keeps the live window.
5. **Proxy route** `traefik.yaml.tmpl`: http to https redirect, `compress` with a 256-byte floor, `text/event-stream`
   excluded so the live stream is not buffered.
6. **CDN caching:** the CDN keeps `.css`/`.js` for hours whatever the origin says, so every asset link carries `?v=` with a
   short hash of `config/web.json` `asset_files`.
7. **Link preview:** `static/og.png` is the real dashboard, empty (map, panels and legend, 1200 x 630) made by `tools/og_image.py` before
   any data arrives (the tool refuses a dashboard holding replay data, whose numbers are not in `docs/MEASURED.md`); absolute URL from `public_url` + `share_image`; `twitter:card` `summary_large_image`.
8. **Uptime:** `deploy/uptime.sh` from cron tagged `KALIS-UPTIME`; paths, failure count and end date in `config/web.json`
   `uptime`. After the end date the job copies the crontab to `~/.config/kalis/` and removes its own line.

## Undo

`deploy/deploy.sh --rollback` restarts the previous image. Full removal: delete the container, the `kalis-state` volume, the
route file `kalis.yaml` in the proxy's dynamic folder, the DNS record and the `KALIS-UPTIME` cron line.
