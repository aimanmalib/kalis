# ADR 0005: Trip engine and clock skew details the PRD leaves open

Status: accepted, 28 Nov 2026 MYT (plan slice P1d).

## Context

PRD 4.5 fixes the trip rules (start above `trip_start_kmh` for `trip_start_s`, end after `trip_end_s` still, haversine over
corrected non-jump points, summary final after the end plus `finality_s`). PRD 4.4 fixes the skew rule (stable records, rolling
median of arrival minus event time over 20 records, compared with the fleet baseline, threshold `skew_threshold_s`). Open: how
trips share the late-data handling of the geofence engine, what "stable" means during a backlog burst, and what happens to
records and decisions already made with the wrong clock.

## Decision

1. **One ledger for both engines.** The event-time machinery of ADR 0004 (points kept in event-time order, re-run on a late
   point, provisional, final, retract, settling, arrival mode for naive) moved to `kalis/timeline.py`. The geofence engine and
   the trip engine are two state machines on it. The geofence behaviour is unchanged (its tests did not change).
2. **Trip times.** A trip starts at the first point of the fast run and ends at the first point of the stop that lasted
   `trip_end_s`. "Still" means at or below `trip_start_kmh`. Speed is the record's `speed_kmh`; a record without one uses the
   implied speed from the previous point. The summary is decided when the stop has lasted `trip_end_s`; finality is counted from
   that point. Its id carries start, end and whole metres, so a trip that moved is a retract plus a new trip. A trip still
   running when the input ends is not reported, in every pipeline alike.
3. **Stable record.** Compared with the record that arrived `skew_stable_span` (5) arrivals earlier on the same device, arrival
   gap and event gap differ by less than `skew_stable_s` (2). The PRD rule compares neighbours; with neighbours, a backlog burst
   (records one event second apart, arriving together) would pass as stable and pull the median by minutes. Five arrivals back
   it does not.
4. **Baseline** = median of the device medians, once at least `skew_min_devices` (3) devices have a full window. With fewer
   devices nothing is corrected. A device is skewed while its median is more than `skew_threshold_s` from the baseline (a full
   window of 20 stable records is the "at least 20 records").
5. **Correction steps.** The applied correction follows the estimate in steps of `skew_step_s` (2), rounded to 100 ms, so a
   drifting clock is re-timed every few minutes, not on every record. Dedupe keys use the raw device time.
6. **Re-timing.** When the applied correction changes, the corrector moves that device's buffered records, watermark, jump
   anchor and history by the change. Records carry `ts_raw`, `skew_s` and `skew_corrected`. When the first record with a new
   `skew_s` reaches the engines, they move the device's points after its newest final decision by the same amount and re-run
   (decisions that moved are retracted and issued again). Final decisions stand.

## Consequences

- Seed 1, full scenario: truck-03 (+90 s) is corrected by 90.0 s after 66 s of its data; truck-07 (0.5 s per minute) is
  corrected once its drift passes 30 s and ends at 58.5 s against 60 s. Before that, truck-07 events carry up to 30 s of
  error, by the PRD threshold.
- New thresholds live in `config/kalis.json` (`skew_stable_s`, `skew_stable_span`, `skew_min_devices`, `skew_step_s`).
- Undo: set `skew_threshold_s` very high to turn correction off; the trip engine is separate from the geofence engine and can
  be dropped from `KalisPipeline.engines` (PRD 3.3 cut order 4 and 5).
