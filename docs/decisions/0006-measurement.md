# ADR 0006: Naive pipeline and measurement details the PRD leaves open

Status: accepted, 28 Nov 2026 MYT (plan slice P1e).

## Context

PRD 4.6 fixes the naive pipeline (same image, same engines, same input, every correction off, arrival order). PRD 2.2 and 4.7
fix the measures, the reference (the same engines over `kind=truth` in event-time order) and matching (device, geofence and type
within `match_tolerance_s`). Open: which decisions are scored, how pairs are formed, and the exact meaning of the trip distance
error, "duplicates let through", "exit alerts while the device is silent" and latency.

## Decision

1. **Naive** (`kalis/naive.py`) reads only `kind=record`, maps it with the same adapter, emits each record (`pipeline=naive`)
   and feeds it to `GeofenceEngine` and `TripEngine` with `event_time=False`. Decisions are final when they fire. It drops truth
   and labels unread, like the corrector.
2. **What is scored.** For each pipeline: every `final` decision not retracted later. The Kalis provisional layer is scored on
   its own: a provisional announcement that matches no reference event (same key, within tolerance) is a provisional false
   alert; retracts are counted.
3. **Matching** is one to one, closest pair first. FP = unmatched output, FN = unmatched reference, both per 100 reference
   events. Rates are pooled over seeds from summed counts; medians and percentiles from pooled samples (nearest rank).
4. **Trip distance error** = (sum over reference trips of |d − d_true|, with d = 0 for a reference trip that has no output trip
   of the same device starting within tolerance, plus the distance of output trips that match no reference trip) ÷ sum of
   d_true. A missed or invented trip counts in full.
5. **Duplicates let through** = output records that repeat one already emitted (same device, `seq`, device timestamp and
   position).
6. **Exit alerts while silent** = false `EXIT` alerts (no reference match) whose event time falls inside a span the device was
   silent. Silent spans come from the injector's labels (`dead_zone`, `outage` on the first copy; gaps over 5 s start a new
   span). A correct exit that happened inside a dead zone and was rebuilt from the backlog is not counted.
7. **Latency** = alert emit time (simulated arrival clock of the pipeline) minus the reference event time, over matched alerts.
   Provisional latency for Kalis uses the first provisional announcement that matches each reference event; for naive,
   provisional and final latency are the same thing.
8. **Targets** live in `config/kalis.json` `targets`; `tools/measure.py` only marks pass or miss. Output holds no clock time,
   so a rerun on the same commit gives the same bytes (`docs/MEASURED.md`, `docs/measured.json`).

## First result (seeds 1 to 5, see `docs/MEASURED.md`)

Kalis misses three targets: false alerts per 100, trip distance error, and false exits inside silent spans. On seed 1 every
Kalis false alert sits next to an injected GPS jump (a parked truck at a customer site gets a false exit and enter pair), so the
suspected cause is jump runs the jump filter accepts as a real relocation. This is reported as measured; the scenario is not
changed. Any engine fix is a later slice and gets its own regression test.

## Consequences

- Only `kalis/measure.py` and `tools/` read truth and labels.
- The dashboard (P2a) reuses `kalis.measure` on its live window.
