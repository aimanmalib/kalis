# ADR 0009: Dashboard (MODE=web) shape

Status: accepted, 28 Nov 2026 MYT (build window, dashboard slice).

## Context

PRD 4.10 fixes FastAPI + uvicorn, SSE with a 15 s heartbeat, `POST /ingest/<token>/<stream>` (256 KB, schema, per token
rate limit, `cf-connecting-ip` only from Cloudflare), four pages, text from `config/i18n`, live measurement with the same
scorer as `tools/measure.py`, and a JSON snapshot every minute. It leaves open: the map, the body format Condense posts,
status codes, how pages are rendered, and limits.

## Decision

1. **Schematic SVG map, no tiles.** Routes (`config/routes/`) and geofences are projected server side into one viewBox; the
   browser places vehicles with the same projection (`/api/map`). PRD allows this; it keeps the CSP to `'self'`, needs no
   tile terms check and no MapLibre bundle. Tiles can be added later behind the same projection.
2. **Ingest body** = one envelope, a JSON array, or JSON lines (whichever the Condense HTTPS output sends). Each envelope is
   checked against PRD 4.8 and against its stream: `kalis` and `naive` take their own pipeline's `record|event|trip|health|
   quarantine`; `truth` takes `truth|label|record`. Wrong token 403, unknown stream 404, over limit 413, bad schema 422,
   rate limited 429. Token from `KALIS_INGEST_TOKEN` or the file named by `KALIS_INGEST_TOKEN_FILE`, compared in constant time.
3. **Rate limit** = token bucket keyed by token + client address; the address is `cf-connecting-ip` only when the TCP peer
   is in the Cloudflare ranges listed in `config/web.json`, otherwise the peer itself.
4. **Pages** are HTML files in `static/html/` (one shared layout) with `{{key}}` slots filled from `config/i18n/<lang>.json`,
   HTML-escaped. Language = `?lang=`, else Accept-Language, else English. One script (`static/app.js`) reads the same text
   from a data attribute. No inline script, so the CSP is `default-src 'self'` with `script-src 'self'`; `style-src` adds
   `'unsafe-inline'` because WebKit refused a style under the strict rule (measured with `tools/shots.py`) and vehicles move
   by inline transforms.
5. **State** = bounded deques in memory (`window_max_envelopes` per stream). Live numbers call `kalis.measure.score` and
   `summarise` over the window every `metrics_every_s` when new data arrived. Snapshot = the window written atomically to
   `$KALIS_STATE_DIR/kalis-state.json`; on start the window is replayed through the same ingest path.
6. **Fonts** Figtree and Geist Mono (SIL Open Font License 1.1), latin subset, self-hosted in `static/fonts/`.
7. `tools/replay.py` posts one offline seed into a running dashboard (labelled offline replay); `tools/shots.py` is the
   browser check (WebKit iPhone 13, WebKit 320 px, Chromium 1280 px, light and dark).

## Consequences

- Every limit, the time zone and the Cloudflare ranges are in `config/web.json`.
- The live window is not the five-seed measurement; the page says so and points to `docs/MEASURED.md`.
- Rollback: `MODE=web` is one entry in `kalis/modes.py`; removing it leaves the transforms untouched.
