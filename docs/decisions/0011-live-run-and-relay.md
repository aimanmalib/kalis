# 0011: Live run over the sandbox Kafka cluster, and the relay role

Status: accepted, 28 Nov 2026

## Context

The Condense install session did not happen before Saturday 20:00 MYT, so PRD 5.4 says run Jalan A: the roles as containers on
the host against the team's topics on the shared sandbox cluster. What the workspace actually offers (owner's kit notes, read
28 Nov) differs from what PRD 4.8 assumed:

- no Split Utility and no HTTPS output connector in the palette;
- `kalis_raw` is filled by a Condense simulator with random worldwide positions (good for proving ingest, useless for geofences);
- the Kafka user cannot create topics, the console can, and the sandbox asks for under ten topics;
- the cluster is `SASL_PLAINTEXT` (already an environment value, no code change).

## Decision

- Topics: `kalis_gen`, `kalis_injected`, `kalis_out`, `kalis_naive_out`, created once by `tools/kafka_topics.py` (with `kalis_raw`,
  5 of 10). The backup generator writes `kalis_gen`, so it never mixes with the simulator's `kalis_raw`.
- No Split: `correct` and `naive` read `kalis_injected` directly. Both already drop `truth` and `label` without reading them
  (tested since P1b), so the Split was only ever a convenience.
- New `MODE=relay` (`kalis/relay.py`): reads `kalis_out`, `kalis_naive_out` and the truth side of `kalis_injected`, posts batches to
  the dashboard ingest. It replaces the missing HTTPS output; the same image can run it as a custom connector in Condense later.
  Topic to stream and allowed kinds live in `config/kalis.json` `kafka.relay`.
- Live generator (`KALIS_LIVE=1`, `config/kalis.json` `live`): the scenario moves to the current minute and is sent in real time
  after a start delay. Offline runs keep the fixed scenario start and stay byte-for-byte deterministic.
- Each run has an id; consumer groups carry it and start at the newest offset (`KALIS_OFFSET_RESET=latest`), so a new run never
  reads leftovers of an earlier one (topic retention is 30 minutes, set by the sandbox).
- `deploy/live.yaml` + `deploy/live.sh start|stop|status`, one container per role, 0.5 CPU each, read-only root.

## Consequences

- The dashboard is fed by the sandbox cluster, which is Condense's Kafka, but the transforms run on our host, not inside a Condense
  Application. README and the about page say so plainly until Jalan B runs.
- The first install page (P1g) still describes Split and HTTP outputs; it is rewritten with the next install slice. The topic names
  `disturbed` and `truth` remain in config for that page only.
- Rollback: `deploy/live.sh stop` (the dashboard keeps what it received); the topics stay (deleting them would not free the quota).
