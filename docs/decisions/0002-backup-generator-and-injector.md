# ADR 0002: Backup generator, injector details and line transport

Status: accepted, 28 Nov 2026 10:40 MYT (plan slice P1a). Revisit when the starter kit's GPS feed is read.

## Context

The starter kit has not arrived, so there is no continuous GPS feed to disturb. The PRD (4.3) allows a backup generator that drives
trucks along stored Bengaluru routes and leaves several details open: where dead zones go, how outages are timed, how the injector
streams, and how the two roles move data before Kafka I/O exists.

## Decision

1. **Routes.** `config/routes/plan.json` lists 10 loops between the sites in `config/geofences.geojson` (2 depots, 6 customers,
   1 restricted zone). `tools/fetch_routes.py` asked the public OSRM demo server once per loop (10 requests, under the limit of 20)
   and stored the answers as `config/routes/r01.geojson` to `r10.geojson`. Route data: OpenStreetMap contributors, ODbL 1.0. The
   generator never uses the network.
2. **Generator.** Truck `n` (`truck-01` to `truck-20`) loops route `(n - 1) mod 10` at OSRM leg speed times a per-truck pace from
   `scenario.json` `generator.pace_factor`, stops at each site for `generator.dwell_s` with ignition off, and starts at a random
   point of its loop so the whole fleet is moving from minute 0. Records are canonical, 1 Hz, event-time order.
3. **Dead zones** are circles centred on a random vertex of distinct routes, picked by seed; size from `dead_zones.radius_m`.
4. **Outages** follow a Poisson process per truck at `random_outage_per_hour`, each `outage_s` long. Seed 1 gives 17 outages
   against 20 expected; this is reported as it is, not tuned.
5. **Randomness** is one `random.Random` per seed and truck, so a truck's disturbances do not depend on how trucks interleave, and
   the same seed gives the same output byte for byte.
6. **Streaming.** The injector keeps a heap of messages keyed by simulated arrival time and releases them once the clean stream's
   event time passes that arrival. `ts_emit` is the simulated arrival. Records, truth and labels from the injector carry
   `pipeline=truth` (the source side); the Split utility routes by `kind`, not by `pipeline`.
7. **Transport.** Until the Docker slice adds Kafka I/O, `MODE=generator` writes JSON lines to stdout and `MODE=inject` reads JSON
   lines from stdin. Input that is already canonical is read as is; anything else goes through `config/kit-map.json`; lines that
   fail become `quarantine` envelopes.

## Consequences

- The video and README must say the stream is generated from stored routes and disturbed on purpose, with the clean stream kept as
  ground truth.
- When the kit's GPS feed is usable, the generator is not deployed; dead zones then need centres on the kit's roads, which is a
  config change (`dead_zones`) plus a small change to `pick_dead_zones`.
