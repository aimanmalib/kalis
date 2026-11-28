# Kalis: working notes for coding agents

- Python 3.12 with `uv` (lock file `uv.lock`). Fast gate: `uv run --frozen pytest -q -m "not io and not pelayar"`.
  Tests marked `io` need a local Kafka-compatible broker; tests marked `pelayar` need a browser.
- One entry point, `python -m kalis`, role chosen by `MODE` (`generator|inject|correct|naive|web`). Register a new mode in
  `kalis/modes.py` `ENTRY_POINTS`.
- Values that may change live in `config/` (`kalis.json`, `scenario.json`, `kit-map.json`, `geofences.geojson`, `i18n/*.json`).
  Code reads them. English and Malay UI files keep identical keys.
- Each file under `kalis/` stays at or under 400 lines.
- The correct mode must never read `kind=truth` or `kind=label`. The scenario is never tuned to make a target pass.
- Every public number comes from `docs/MEASURED.md`.
- Secrets (Kafka credentials, ingest token) are runtime environment only. Never commit them.
- Design decisions: `docs/decisions/`. Architecture: `docs/ARCHITECTURE.md`. One line per work slice: `docs/BUILD-LOG.md`.
