# ADR 0003: Corrector details the PRD leaves open

Status: accepted, 28 Nov 2026 11:50 MYT (plan slice P1b).

## Context

PRD 4.4 fixes the corrector's steps and thresholds (`config/kalis.json`, appendix A). Some details are open: what counts as
processing time offline, when a quiet device's buffer is let go, which records count as late, how a jump is confirmed, and two
values the appendix does not list.

## Decision

1. **The ban is structural.** `Corrector.feed()` returns at once for any envelope whose `kind` is not `record`, before the payload is
   looked at. Two tests hold it: the same input with and without `truth` and `label` envelopes gives byte-identical output, and a
   payload that raises when read is never read. Switching the check to also accept `truth` turns both tests red (build log, P1b).
2. **Processing time** is the `ts_emit` of the incoming envelope (its arrival). Offline replays and live runs follow the same clock.
3. **Late.** A record joins the per-device heap when its event time is newer than the last record already released, even if it is
   under the watermark: it can still leave in order. Only a record at or behind what already left is `order=late` (emitted at once
   as a correction, for the geofence and trip engines to recompute from). Older than `history_min` behind the newest event time is
   `too_late`: counted in health, not emitted.
4. **Idle release.** When a device has sent nothing for `allowed_lateness_s` of processing time, its heap is released in full. A
   device that goes quiet does not keep its last 15 seconds hidden until it comes back.
5. **Jumps.** In order, a point whose implied speed from the last good point is above `max_speed_kmh` is held. When a later point is
   plausible again, the held points (at most `jump_max_records`) leave as `quality=jump`. If more than that many pile up, the track
   moved for real and they leave as `ok`. A late record is a jump when it is implausible against both event-time neighbours.
   Gaps under one second are treated as one second.
6. **Silence** starts at the device's newest event time once it has sent nothing for `silence_s` and its last reported speed was
   above `silence_min_kmh`. Any new record ends it.
7. **New config values** (not in appendix A, which stays as it is): `dedupe_ttl_s` 3600 (the PRD's one-hour key lifetime) and
   `silence_min_kmh` 5 (the PRD's "moving above 5 km/h").
8. **Health** comes every `health_every_s` of processing time for every device seen, with counts, percentages, silence and the
   watermark. `skew_s` is `null` until clock-skew detection lands (plan P1d).

## Consequences

Seed 1, full scenario (144000 clean records): every record comes out exactly once, in-order output is strictly ascending per
device, and jump flags agree with the injector's labels on 1473 records with no false flags and 41 jump records not caught. These
are slice checks, not public numbers; public numbers come from `docs/MEASURED.md` (plan P1e).
