# ADR 0004: Geofence engine details the PRD leaves open

Status: accepted, 28 Nov 2026 MYT (plan slice P1c).

## Context

PRD 4.5 fixes the geofence rules: sites from `config/geofences.geojson`, ENTER after `geofence_enter_records` points inside
(buffer `geofence_buffer_m`), EXIT after `geofence_exit_records` points outside, events `provisional` then `final` (watermark
past the event by `finality_s` and the device not silent) or retracted when late data changes them. Open: what the buffer does,
which time an event carries, how a late point is folded in, and how often a burst of late points may change what consumers see.

## Decision

1. **The buffer is a no-vote ring.** A point inside the shape votes `in`; a point more than `geofence_buffer_m` beyond the edge
   votes `out`; a point in between votes nothing and does not break a run. A truck parked on the fence line does not flap.
2. **Event time** is the first point of the run that confirmed the change (the first point inside for ENTER, the first point
   clear of the buffer for EXIT). Every site starts as "outside" for a device; the reference run on ground truth follows the
   same rule, so the comparison stays fair.
3. **Late points re-run the state machine.** Per device, points stay in event-time order for `history_min`, with the site state
   after each point. A late point is inserted where it belongs and the machine runs again from there. Event ids are
   `device:site:type:ts_event`, so an unchanged decision keeps its id and a moved one is a retract plus a new event.
4. **Announce once a burst has settled.** After a dead zone a device can send its backlog newest first; each of those records
   is late and would move an event by a second, one retract each. The pipeline treats a device as *settling* while late
   records keep coming (a late record within the last `allowed_lateness_s` of processing time). While settling, decisions
   change quietly; they are published, and can become final, only once the device has settled. Finality is held the same way
   as for silence. Seed 1, full scenario: 899 retracts (443 of them after final) without this rule, 7 (0 after final) with it.
5. **Jump points** (`quality=jump`) are never used. A record older than the kept history is ignored by the engine (the
   corrector already counts it as `too_late`).
6. **Naive mode** is the same class with `event_time=False`: points in arrival order, decisions final at once, never retracted.
7. **End of input** (`flush`) publishes everything and makes every remaining provisional event final.

## Consequences

A provisional event after a newest-first burst appears up to `allowed_lateness_s` later than it could; in exchange the output
does not stutter. No new config values.
