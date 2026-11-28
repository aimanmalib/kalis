# ADR 0018: The live run never ends

Status: accepted, 29 Nov 2026 01:30 MYT (PJ3). Amends ADR 0011 (one live run = 120 minutes).

## Context

Judging runs from 30 Nov to 2 Dec. The live generator played the 120-minute scenario once and exited with code 0, so the map on
`kalis.sasateguh.com` froze while every page still answered 200: the pre-submission review found `last_post` 2,430 s old and all
trucks "silent", and the uptime watch said nothing. Two scenario values also assume a 120-minute run: outages are drawn only
over `minutes`, and truck 7's clock drift (0.5 s per minute) has no bound, which after three days would be 36 minutes off.

## Decision

1. `generate(..., endless=True)` keeps ticking past `minutes`. The live role (`KALIS_LIVE=1`) uses it; offline runs and tests do
   not. Positions were already periodic in each truck's loop, so nothing else changes. The live generator container now restarts
   unless stopped, like the other roles.
2. Outages past the scenario length come from a second random stream per device (`kalis-inject-later:<seed>:<device>`), drawn
   when a record passes the next start. The first `minutes` keep the original stream, so the offline output is the same bytes
   (seed 1, generator piped into the injector: sha256 `cb8af206…` before and after). Windows already passed are dropped.
3. `drift_max_s` (60) in `config/scenario.json` caps drift. 0.5 s per minute reaches it at minute 120, the end of an offline
   run, so offline numbers do not move; in a live run the drifting truck then has a constant offset, which the skew detector
   handles. The scenario is not tuned: no target depends on the cap.
4. `deploy/uptime.sh` also checks data freshness: the oldest `last_post` of `uptime.fresh_streams` on `/api/health` must be
   under `uptime.fresh_s` (120 s). Two stale runs in a row give one warning, recovery one info line, the same once-a-day rule
   as the page check. It is skipped while pages fail, because that warning already went out.
5. `tools/soak.py` (settings `config/soak.json`) runs eight simulated hours through the injector, Kalis and naive in one
   process, unpaced (effective pace is reported; it must be at least the 20 the review asked for). After each hour it records
   the retained size of each role's state and the process RSS, and scores the hour with the offline measurer. Pass = the largest
   state of each role in the second half within 10 % of its largest in the first half, and Kalis's false and missed alerts in the second half no worse than the
   first half plus 5 per 100 reference events. Result: `docs/soak.json`.

## Not covered

The dashboard's own state was not part of the soak at first, and its duplicate-key sets grew with the run. ADR 0019 caps them
and adds the dashboard to the soak.

## Undo

`git revert` the commit; the live generator then exits after 120 minutes again, and `deploy/live.sh start` begins a new run.
