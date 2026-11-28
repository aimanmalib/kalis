# ADR 0020: The live scoreboard is a rolling window with a finality horizon

Status: accepted, 29 Nov 2026 03:50 MYT (PJ6). Follows ADR 0009 and ADR 0019.

## Context

The live page scored each pipeline with the offline measurer over everything received so far. Two things made the live
table misleading (pre-submission review, appendix D):

1. A run that is still going has reference events younger than Kalis's confirmation time (`finality_s` 120 plus
   `silence_s` 60). They counted as "missed" for Kalis, so at minute 42 of seed 1 the row read 9 | 2 instead of 9 | 0, and
   the live page showed 18 | 17 once redeploys were added.
2. Outputs lost while the dashboard was restarting stayed "missed" for both pipelines for the rest of the run.

The "Median time error" row read 0.0 s | 0.0 s on both sides and said nothing.

## Decision

1. `measure.score` takes two optional bounds. `since_ms` = start of the rolling window: unmatched alerts within one match
   tolerance of that edge are not counted (their partner may have left the window). `until_ms` = the finality horizon:
   an unmatched reference event newer than it is counted as `awaiting`, not missed, for both pipelines. The offline
   measurer passes neither, so `docs/MEASURED.md` is unchanged.
2. The dashboard keeps its windows in event time: each new truth record moves the window end, and reference events,
   outputs and silence labels older than `score_window_min` (60) are dropped. `final_horizon_s` is 300; a test keeps it
   at or above `finality_s + silence_s`. Both in `config/web.json`.
3. The table shows "Awaiting confirmation" as its own row and "False exits while a truck was silent" in place of the
   median time error.
4. A Data path strip names the five blocks (the Condense application names) with live figures: Kalis's median hold
   (`lag_samples` recent records), the messages the relay posted and the age of the last post. No delivery delay is shown:
   pipeline stamps follow the simulated event clock, which the live generator floors to the start minute, so wall clock
   minus stamp measured 44 s on a healthy run and would have been a wrong number. Where the
   blocks run comes from `blocks_on` in `config/web.json` (`host` now, `condense` after the install), so the sentence
   changes without a code change.
5. Hero links (video, pipeline, source) come from `links` in `config/web.json`; an empty URL hides the link.

## Measured

- Seed 1 cut at minute 42 without flushing (`tests/test_live_score.py`): missed 9 | 0, false 91 | 6, awaiting 0 | 2, false
  exits while silent 13 | 2, the same as the review's simulation. With the horizon at 0 Kalis's young events come back as
  missed (the old behaviour).
- Posts lost for minutes 5 to 10: with no window Kalis keeps missed alerts for good; with a 20-minute window they age out.

## Consequences

The live numbers cover the last hour, not the whole run; the five-seed numbers stay the reference. After the last deploy
before judging, the snapshot volume is emptied and a new live run starts so the window holds no gap.
