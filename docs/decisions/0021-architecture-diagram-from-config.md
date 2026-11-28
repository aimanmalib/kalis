# 0021. The architecture diagram is drawn from config

Date: 2026-11-28 · Status: accepted · Slice: PJ5 (c, d)

## Context

The pre-submission review asked for a new architecture diagram: the Condense box should hold the blocks that really run
there, the host should hold the dashboard, and Kafka and the Condense Data Simulator should be shown. The old hand-drawn
`docs/architecture.svg` placed the transforms inside "Condense Kafka" while they still run on our host, and it still listed
"time error", a metric the dashboard dropped in PJ6. Where the blocks run will change once the owner installs them in
Condense, and a hand-drawn file would go stale again.

## Decision

- `tools/architecture_svg.py` draws `docs/architecture.svg` from config: blocks from `config/condense.json` `blocks`, topic
  wiring from `config/kalis.json` `kafka.modes` and `kafka.relay`, where the blocks run from `config/web.json` `blocks_on`
  (the same value that picks the dashboard's Data path sentence), labels from `config/condense.json` `diagram`, colours
  from the light `:root` tokens in `static/app.css`. Only the grid position of each block is in code.
- With `blocks_on` = `host` the pipeline frame reads "Our host · the same five blocks, until the Condense install"; with
  `condense` it becomes the Condense workspace frame. Topics are always drawn as Condense Kafka topics. `kalis_raw` and the
  Data Simulator are drawn apart, marked as not read by Kalis.
- `tests/test_architecture_svg.py` fails when the committed SVG differs from what the config draws, so changing
  `blocks_on` after the install without redrawing turns the gate red.
- README gains "Judge in 60 seconds", a short environment table, "Challenges", "Next steps" and "Reuse, licences and
  outside help". The challenges and next steps follow the submission text, without numbers that are not in MEASURED.md.

## Consequences

After the Condense install (K5): set `blocks_on` to `condense`, run `tools/architecture_svg.py`, and rewrite README
"Where Condense is used" and the second step of "Judge in 60 seconds" to the real state (PJ5 e). The deck keeps its own dark
diagram (`tools/deck_img.py`, ADR 0013); PJ7 regenerates it once after K5.

Undo: `git revert` the slice; the old SVG returns.
