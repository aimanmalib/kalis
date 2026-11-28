# 0014. Demo video with the house video engine

Status: accepted, 2026-11-28

## Context

The PRD asks for a 90 to 115 second, 1080p, 16:9 demo with burned-in English captions, the real product inside the first ten
seconds, and a story: a false "truck left the customer site" alert, the two pipelines on the same data, arrival time against
event time, the Condense pipeline, the measured numbers, and an end card with repo, demo and the AI voice label. The narration is
an AI clone of the owner's voice.

## Decision

- The film is built with the house engine (`pakej video init`, `suara`, `bina`, `akhir`). Files kept in git: `video/skrip.json`
  (narration and captions), `video/filem.json` (length, voice start times, every on-screen text and cue time), `video/index.tmpl`
  (HyperFrames composition), `video/assets/` (captures of the deployed dashboard, the logo and the pipeline figure),
  `video/garis.json`, `video/hyperframes.json`, the final `video/demo.mp4` and `video/JANA.json` (hashes, loudness, length).
  The voice cache, renders and the generated `video/index.html` stay local (`.gitignore`).
- The look is the dashboard's dark route sheet (`docs/DESIGN.md`): Kalis is the only colour, the naive pipeline is hollow ink.
  Scenes: the false alert over the real alert feed, the dashboard in a browser frame, an arrival-against-event-time plot where the
  dead-zone burst lands out of order and then moves back to event time, the watermark sorting records and dropping a duplicate
  and a jump, the Condense pipeline figure, the measured table, two phone captures, the end card.
- Numbers on screen and in the narration come from `docs/MEASURED.md` (offline, five seeds pooled), and the three missed targets
  are named on screen.
- The owner's own Condense screenshots do not exist yet (install session pending), so the Condense scene uses the pipeline
  figure from the deck and says the live run used the Condense sandbox Kafka cluster, which is what happened.
- `tools/video_stills.py` saves still frames of the composition for review before a render.

## Consequences

Changing a line of narration costs voice credits for that line only (cache by hash). Changing text or timing needs only
`pakej video bina` and `akhir`. If the owner's Condense screenshots arrive, the Condense scene can show them instead of the figure.
