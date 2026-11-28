# Contributing to Kalis

Thank you for looking. Kalis was built during Configure 2026 by one person; issues and small pull requests are welcome.

## Set up

You need Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --frozen
uv run --frozen pytest -q -m "not io and not pelayar"
```

Tests marked `io` need Docker (they start a throwaway Redpanda broker). Tests marked `pelayar` need a browser.

## Rules for changes

- Values that may change (thresholds, scenario, geofences, topic names, UI text) live in `config/`. Code reads them.
- UI text goes in both `config/i18n/en.json` and `config/i18n/ms.json` with the same keys.
- Each file under `kalis/` stays at or under 400 lines.
- The correct mode must never read `kind=truth` or `kind=label`.
- Do not tune `config/scenario.json` to make a target pass. If a change moves a number, run `uv run --frozen python tools/measure.py --jobs 3` and commit the new `docs/MEASURED.md` with it.
- A bug fix comes with a test that fails on the old code.
- A design decision that is not obvious gets a short record in `docs/decisions/`.
- Never commit credentials. Kafka settings and the ingest token are runtime environment only.

## Reporting a security problem

Please do not open a public issue. See [`.github/SECURITY.md`](.github/SECURITY.md).
