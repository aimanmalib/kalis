# Next

## Start here

- `MODE=generator`, `MODE=inject` and `MODE=correct` work over JSON lines (stdin/stdout): `MODE=generator SEED=1 python -m kalis |
  MODE=inject SEED=1 python -m kalis | MODE=correct python -m kalis`. Other modes exit with code 2 until their slice lands. Kafka I/O
  comes with the Docker slice (ADR 0002). Corrector details: ADR 0003.
- Backup routes are stored in `config/routes/` (OSRM, ODbL); do not fetch again.
- `config/kit-map.json` is an assumed message shape (`"assumed": true`). Replace the paths once 5 to 10 real starter-kit messages
  are read; set `assumed` to `false`.
- `config/kalis.json` `kafka.team_prefix` is empty until the Condense Kafka login arrives.
- `docs/hantar/HANTAR.md` is written in the README and submission slice (the house template failed the public text style check, so it was not kept).
- Next slice: geofence engine by event time (enter and exit events: provisional, final or retracted; no exit while silent), fed by the corrector's
  `record` output and its `watermark()` / `silent_since()`.
