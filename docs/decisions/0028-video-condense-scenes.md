# 0028. Video: real Condense scenes, input records and what is simulated

Status: accepted, 2026-11-29. Extends 0014.

## Context

The official rules allow a video of up to five minutes and ask it to show the Condense pipeline running, the input events, and
which parts are simulated. Video v1 (95 s) showed a drawn pipeline figure instead of the workspace, showed no real records, and
did not say what was simulated. Since the install session, the five blocks run in the Condense workspace and two captures of
it exist (the pipeline list with every block Running, and the Logs tab of `kalis-correct`).

## Decision

- Keep the v1 film and its first four scenes unchanged. Replace the figure scene with the pipeline list capture in a browser
  frame; accent rings follow the voice (Running count, the input connector, the inject transform).
- Add three scenes: the `kalis-correct` Logs tab with a push-in on the 30-second count line; three real input records (the first
  duplicate and the first record more than three minutes late, seed 1), printed by `tools/video_records.py` from the same
  generator and inject code the blocks run; and "What is simulated" after the measured table.
- Add one closing line over the phone scene: why event time matters and that Kalis reports its own error rate.
- The record scene says the records come from the inject transform on seed 1. It does not claim to be a Kafka console capture,
  because no console capture of the input topic exists.
- Length 152 s; caption groups up to eight words so no caption is a single orphaned word. The end card adds
  "All vehicle data is simulated."
- The house submission check limit for this entry's video moves from 120 s to the official 300 s.

## Consequences

New lines cost voice credits once (cache by hash). Live counters in the Logs capture are shown, not narrated; narrated numbers
stay the five-seed figures from `docs/MEASURED.md`. Undo: `git revert` this slice and restore the previous `video/demo.mp4`.
