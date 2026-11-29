# 0029. Final measurement and the live snapshot from the Condense workspace

Status: accepted, 2026-11-29. Amends 0011 (live record) and 0020 (rolling window).

## Context

The live section of `docs/MEASURED.md` still described the run of 28 Nov, when the five roles ran as containers on our host
("not yet inside a Condense Application"). Since the install (ADR 0025) the blocks run in the Condense workspace, and the
dashboard scores a rolling 60-minute event-time window with an awaiting row (ADR 0020). The recorder still printed the
removed median time error row and treated the run as a fixed 120-minute scenario, although the live generator never stops
(ADR 0018). The README results section had no test tying its numbers to `docs/MEASURED.md`.

## Decision

- `tools/live_record.py` takes the place the blocks run from `config/web.json` `blocks_on`. With `condense` it says the five
  blocks run as applications in the team's Condense workspace; the host text stays for the fallback.
- When the dashboard reports a rolling window, the section is called a snapshot: it names the window and the finality
  horizon, says the envelope counts cover the whole run, and reports minutes since the start instead of "the full scenario".
- Rows follow the dashboard: awaiting confirmation added, false exits while a truck was silent kept, median time error dropped.
- `--run` for the blocks in Condense is the minute the dashboard snapshot was emptied after the PJ5 (e) deploy
  (`202611290044`, deploy tag `e485e04-202611290044`). Seed 1: the install page sets no `SEED`, so the first scenario seed
  applies.
- The offline table is rerun once with `tools/measure.py` on the final engine. The README results section is checked by the same
  number test as the submission text.

## Undo

`git revert` of this slice restores the old recorder and section; `tools/live_record.py --run 202611281248` cannot rebuild the
old host numbers (the dashboard no longer holds that run), so the old section lives only in git history.
