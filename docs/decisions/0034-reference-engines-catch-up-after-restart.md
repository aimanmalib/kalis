# 0034. The scoreboard's reference engines catch up after a restart

Status: accepted, 2026-11-29.

## Context

The live scoreboard computes its reference events itself: the dashboard runs the geofence and trip engines over the
truth stream. Those engines live in the dashboard process and are not in its snapshot, so after a restart they start
empty while the five blocks in Condense keep running. An empty geofence engine treats every truck as outside every site:
a truck parked in a site gets an ENTER once its first records are in, and a trip already under way gets a start at the
first record. The pipelines saw no such event, so the scoreboard counted them as missed alerts for both pipelines, eleven
minutes after the restart (the finality horizon), for the next hour (the window). On 29 Nov two deploys did this to the
live board: Kalis showed 15 missed alerts and the naive pipeline 30 (independent review, `/api/state` read 13 times).

## Decision

- After `load()` resumes a snapshot, a reference event or trip whose event time is within `ref_warm_s` (`config/web.json`,
  1 s) of that truck's first truth record in this process is dropped: it is the engines catching up, not a real event.
  Every ENTER of a parked truck and every trip already under way starts exactly at that first record.
- A fresh state (no snapshot, the start of a run) keeps the engines' normal behaviour, where first records at the depots
  are real ENTERs; the existing scoreboard test for minute 42 of seed 1 is unchanged.
- `tests/test_live_score.py` feeds seed 1 to one dashboard, and the same records to a dashboard that saves its snapshot at
  minute 21 and resumes in a new process. Missed and false alerts must be equal for both pipelines. With `ref_warm_s: 0`
  (sabotage) the restart again adds missed alerts to both, as it did live.

## Consequences

A deploy or a crash no longer changes the scoreboard. A real event that starts within one second of a truck's first
record after a restart is dropped as well; at one record per truck per second that is at most the first record.
The artefacts already on the live board from the two deploys age out of the 60-minute window on their own. Undo: set
`ref_warm_s` to 0 or `git revert`.
