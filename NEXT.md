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
- Next slice: naive pipeline `MODE=naive` (corrector off: `GeofenceEngine(..., event_time=False)` and
  `TripEngine(..., event_time=False)` on raw records in arrival order), the measurer, and `tools/measure.py` over seeds 1 to 5
  writing `docs/MEASURED.md`. Reference = both engines on `kind=truth` sorted by event time. Report targets that are missed;
  never tune the scenario.
