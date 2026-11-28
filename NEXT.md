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
- Next slice: trip engine (start above `trip_start_kmh` for `trip_start_s`, end after `trip_end_s` still, haversine over
  non-jump corrected points, summary final after end + `finality_s`) and clock skew detection (device 3, +90 s). Hook trips into
  `kalis/pipeline.py` the way the geofence engine is; naive = `GeofenceEngine(..., event_time=False)` fed raw records.
