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
- Submission (ADR 0015): `docs/hantar/HANTAR.md` = one section per form field (rules V1.1 section 10), two Condense versions.
  Owner page: `uv run --frozen python tools/hantar_page.py` writes `~/portal/uploads/kalis-HANTAR.html` (full commit id at
  render time, open `<<TBD` slots listed). Re-render after every commit and after filling a slot (it refuses an uncommitted tree). Open: `condense-version`
  (after the install), `youtube-url` (after the owner uploads). Field names follow the form once its screenshots arrive.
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
  created once with `tools/kafka_topics.py`; with the simulator's `kalis_raw` that is 5 of 10). `status`, `stop`. The live generator never stops (ADR 0018: endless loop, outages keep coming, drift capped by
  `drift_max_s`); `KALIS-UPTIME` warns when `/api/health` `last_post` is older than `uptime.fresh_s`. Soak: `uv run --frozen python
  tools/soak.py` (8 simulated hours, `config/soak.json`, result `docs/soak.json`). A new run gets a new id and fresh consumer groups, but the dashboard keeps the old
  run's data: clear the `kalis-state` volume (stop `kalis-web` first) before a clean rerun, e.g. for the video.
- Live numbers: `uv run --frozen python tools/live_record.py --run <id>` rewrites only the live section of `docs/MEASURED.md`
  and `docs/live-run.json`. Run it again after the run ends for the full-run figures; `tools/measure.py` keeps that section.
- Install page (`~/portal/uploads/kalis-CONDENSE.html`): Path B (ADR 0012). Re-render after any change to `config/condense.json`
  or the template: `uv run --frozen python tools/condense_page.py`. Condense runs inject, correct and naive from GitLab
  `kalis-cfg-uhyr/kalis`; `bash deploy/live.sh stop` before the boxes deploy, `bash deploy/live.sh fleet` once they are green
  (generator and relay only). Before the Sunday 10:00 MYT session the GitLab repo must hold the code (push recipe in the owner's
  kit notes; nothing pushed by the builder yet), and the session flow (helper drives a desktop tab, owner presses Publish) is untested.
- UI polish done (P3a, `docs/DESIGN.md` components, screens in `docs/screens/`).
- README v1, `AI_USAGE.md`, `docs/hantar/HANTAR.md`, CONTRIBUTING and `.github` templates done (P3b); `gilap readme ~/kalis` passes.
  README images: `docs/brand/logo.svg`, `docs/images/` (GIF from `tools/gif.py` against the live site; PNG crops of
  `docs/screens/`). README links the slides; the video link comes in P3d. HANTAR open slots: see the submission line above. Before the repo goes public: CLAUDE.md,
  NEXT.md and the house templates in `docs/hantar/` (GALERI, NARATOR, POLISI-AI, SKRIP-VIDEO) are internal notes (gilap warns);
  the repo description is unset. Rerun `tools/live_record.py --run 202611281248` once that run has ended.
- Slides (P3c, ADR 0013): edit `deck/kandungan.json`, images from `tools/deck_img.py`, rebuild with `python3 -P -E ~/hackathon/pakej dek ~/kalis`, check with the
  engine's `semak.py` and `ukur_saiz.py … 24`, look at every page, copy `docs/deck.pdf` to `~/portal/uploads/kalis-deck.pdf` (same sha256).
- Demo video (ADR 0014): `python3 -P -E ~/hackathon/pakej video bina ~/kalis` then `video akhir` rebuilds `video/demo.mp4` and
  `video/JANA.json` from `video/skrip.json`, `video/filem.json` and `video/index.tmpl` (voice cache in `video/work/`, not tracked;
  a changed narration line costs voice credits). Stills before a render: `tools/video_stills.py`. Copy the result to
  `~/portal/uploads/kalis-demo.mp4`.
