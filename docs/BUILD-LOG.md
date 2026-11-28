# Build log

One line per work slice, newest last. Times in MYT (UTC+8).

- 2026-11-28 06:58 · P0a · DNS `kalis.sasateguh.com` created (proxied A, resolves via 1.1.1.1); event API re-read once (submission
  deadline unchanged, `rounds` still empty, official rules v1.1 read: 5 weighted criteria, Condense 30 %); starter kit and Kafka login not
  received yet; ADR 0001 Kafka path recorded.
- 2026-11-28 08:26 · P0b · Python 3.12 + uv package scaffold: `python -m kalis` reads `MODE`, canonical schema + envelope, kit adapter driven by `config/kit-map.json` (assumed shape, 8 quarantine reasons), `config/kalis.json` (appendix A + Kafka names), `config/scenario.json` (appendix B), EN + BM UI text; MIT licence; 38 tests pass. Submission checklist templates copied to `docs/hantar/`; event checklist set to standard 2, event name "Configure 2026", repository not yet required public.
- 2026-11-28 10:45 · P1a · `MODE=generator` (20 trucks on 10 stored OSRM loops, 10 requests sent once) and `MODE=inject` (dead zones, outages, duplicates, GPS jumps, clock skew and drift, jitter; truth and labels kept apart), JSON lines on stdin/stdout until Kafka I/O; `config/geofences.geojson` (2 depots, 6 customers, 1 restricted). Seed 1, full scenario: 144000 clean records, duplicate rate 2.02 % (target 2 %), jump starts 0.525 % (0.5 %), 17 outages (20 expected), oldest-first bursts within 20 % of 0.7; same seed gives the same bytes. 48 tests pass. ADR 0002.
