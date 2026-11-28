# Next

## Start here

- `MODE=generator` and `MODE=inject` work over JSON lines (stdin/stdout): `MODE=generator SEED=1 python -m kalis | MODE=inject
  SEED=1 python -m kalis`. Other modes exit with code 2 until their slice lands. Kafka I/O comes with the Docker slice (ADR 0002).
- Backup routes are stored in `config/routes/` (OSRM, ODbL); do not fetch again.
- `config/kit-map.json` is an assumed message shape (`"assumed": true`). Replace the paths once 5 to 10 real starter-kit messages
  are read; set `assumed` to `false`.
- `config/kalis.json` `kafka.team_prefix` is empty until the Condense Kafka login arrives.
- `docs/hantar/HANTAR.md` is written in the README and submission slice (the house template failed the public text style check, so it was not kept).
- Next slice: `MODE=correct` (dedupe, ordering buffer and watermark, jump filter, silence) with the "never reads truth or label" test.
