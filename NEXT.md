# Next

## Start here

- `MODE=generator`, `inject`, `correct` and `naive` work over JSON lines (stdin/stdout): `MODE=generator SEED=1 python -m kalis |
  MODE=inject SEED=1 python -m kalis | MODE=correct python -m kalis`, or over Kafka when `KAFKA_BOOTSTRAP_SERVERS` is set
  (`docs/CONDENSE.md`, ADR 0007). Corrector details: ADR 0003. `MODE=correct` now also emits geofence `event` envelopes
  (`provisional`, `final`, `retract`; ADR 0004).
- Backup routes are stored in `config/routes/` (OSRM, ODbL); do not fetch again.
- `config/kit-map.json` is an assumed message shape (`"assumed": true`). Replace the paths once 5 to 10 real starter-kit messages
  are read; set `assumed` to `false`.
- Kafka login is in the owner's local env file (outside the repo). The sandbox user cannot create topics: the six `kalis_*`
  topics are created once in the Kafka console (budget: under ten) when the kit's input topic is known. Image: `kalis:dev`
  (`git ls-files -co --exclude-standard | tar -T - -cf - | ~/bin/bina-imej.sh -t kalis:dev -`). I/O test:
  `uv run --frozen pytest -q -m io -s tests/test_kafka_redpanda.py`.
- `docs/hantar/HANTAR.md` is written in the README and submission slice (the house template failed the public text style check, so it was not kept).
- `MODE=correct` also emits `trip` envelopes (start, end, distance; provisional, final, retract) and corrects clock skew
  (records carry `ts_raw`, `skew_s`, `skew_corrected`; health carries `skew_s` and `skew_estimate_s`). ADR 0005.
- `MODE=naive` works the same way (`... | MODE=naive python -m kalis`). Offline numbers: `uv run --frozen python tools/measure.py`
  (`--jobs 3`, about 5 minutes) writes `docs/MEASURED.md` and `docs/measured.json`; definitions in ADR 0006. Kalis misses three
  targets (false alerts, trip distance, false exits while silent); on seed 1 every false alert is next to a GPS jump. Report as
  measured; an engine fix needs its own regression test and a rerun.
- `MODE=web` is the dashboard (ADR 0009, `docs/DESIGN.md`): `PORT=8000 KALIS_INGEST_TOKEN=... KALIS_STATE_DIR=<volume> MODE=web
  python -m kalis`. Fill it offline with `tools/replay.py --seed 1 --upto 0.4` (labelled offline replay); browser check with
  `~/ops/autopilot/bin/ujian-pelayar.sh uv run --frozen --with playwright==1.58.0 python tools/shots.py --url ... --out ...`.
  Limits, time zone and Cloudflare ranges: `config/web.json`.
- Live at `https://kalis.sasateguh.com` (ADR 0010). Redeploy: commit, `bash deploy/deploy.sh`, then commit `deploy/CURRENT_TAG`
  and `deploy/PREVIOUS_TAG`. `--status`, `--rollback`. Host values in `deploy/hos.env` (not tracked); the container token file is
  named there. Cron `KALIS-UPTIME` (`deploy/uptime.sh`, settings `config/web.json` `uptime`) removes itself after 2026-12-10.
  Share card: `tools/og_image.py` on the empty dashboard only (it refuses one holding data).
- Live run (Jalan A, ADR 0011): `bash deploy/live.sh start [seed]` runs generator, inject, correct, naive and relay as containers
  on the dashboard's image against the sandbox cluster (topics `kalis_gen`, `kalis_injected`, `kalis_out`, `kalis_naive_out`,
  created once with `tools/kafka_topics.py`; with the simulator's `kalis_raw` that is 5 of 10). `status`, `stop`. One run = 120
  real minutes, then the generator exits. A new run gets a new id and fresh consumer groups, but the dashboard keeps the old
  run's data: clear the `kalis-state` volume (stop `kalis-web` first) before a clean rerun, e.g. for the video.
- Live numbers: `uv run --frozen python tools/live_record.py --run <id>` rewrites only the live section of `docs/MEASURED.md`
  and `docs/live-run.json`. Run it again after the run ends for the full-run figures; `tools/measure.py` keeps that section.
- The install page (`~/portal/uploads/kalis-CONDENSE.html`, P1g) is out of date: it still shows a Split Utility, three HTTP
  outputs and a token in a URL, none of which fit the workspace (kit notes in the owner's file drop). Rewrite it for Jalan B
  (custom transforms + relay as a custom connector, GitLab repo) before the Sunday 10:00 MYT install session.
- Next slice: entry `masuk --repo` and `hantar.json` `demo.url` (P2d), then UI polish (P3a).
