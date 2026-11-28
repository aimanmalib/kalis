# Next

## Start here

- `MODE=generator`, `MODE=inject` and `MODE=correct` work over JSON lines (stdin/stdout): `MODE=generator SEED=1 python -m kalis |
  MODE=inject SEED=1 python -m kalis | MODE=correct python -m kalis`. Other modes exit with code 2 until their slice lands. Kafka I/O
  comes with the Docker slice (ADR 0002). Corrector details: ADR 0003. `MODE=correct` now also emits geofence `event` envelopes
  (`provisional`, `final`, `retract`; ADR 0004).
- Backup routes are stored in `config/routes/` (OSRM, ODbL); do not fetch again.
- `config/kit-map.json` is an assumed message shape (`"assumed": true`). Replace the paths once 5 to 10 real starter-kit messages
  are read; set `assumed` to `false`.
- `config/kalis.json` `kafka.team_prefix` is empty until the Condense Kafka login arrives.
- `docs/hantar/HANTAR.md` is written in the README and submission slice (the house template failed the public text style check, so it was not kept).
- `MODE=correct` also emits `trip` envelopes (start, end, distance; provisional, final, retract) and corrects clock skew
  (records carry `ts_raw`, `skew_s`, `skew_corrected`; health carries `skew_s` and `skew_estimate_s`). ADR 0005.
- `MODE=naive` works the same way (`... | MODE=naive python -m kalis`). Offline numbers: `uv run --frozen python tools/measure.py`
  (`--jobs 3`, about 5 minutes) writes `docs/MEASURED.md` and `docs/measured.json`; definitions in ADR 0006. Kalis misses three
  targets (false alerts, trip distance, false exits while silent); on seed 1 every false alert is next to a GPS jump. Report as
  measured; an engine fix needs its own regression test and a rerun.
- Next slice: Dockerfile and Kafka I/O (`confluent-kafka`, SASL/TLS from runtime env), I/O tests on a local Redpanda, `docs/CONDENSE.md`.
