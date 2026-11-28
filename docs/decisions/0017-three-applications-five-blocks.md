# ADR 0017: Three applications, five blocks, all in Condense

Status: accepted, 29 Nov 2026 00:30 MYT (PJ2). Extends ADR 0012; Path B stays as the fallback.

## Context

The pre-submission review (PJ2) found that the rules screen for a pipeline that runs on Condense before scoring, and that other
teams publish one repo three times: as an Input Connector, a Transform and an Output Connector, with ENVs filled per deployment
and passwords as masked variables. Under ADR 0012 the fleet generator and the dashboard relay ran on our host, so only three of
Kalis's five roles ran in Condense. A block's Logs tab also showed one line at start and one at exit, so a running block looked idle.
ADR number 0013 named in the review was already taken by the deck decision.

## Decision

1. One repo, three applications: `kalis-gen` (Input Connector, `MODE=generator`, `KALIS_LIVE=1`), `kalis` (Transform, used by the
   `inject`, `correct` and `naive` blocks) and `kalis-relay` (Output Connector, `MODE=relay`,
   `KALIS_RELAY_URL=https://kalis.sasateguh.com`). Names, versions, blocks and their extra ENVs live in `config/condense.json`;
   topics come from `config/kalis.json` (`kafka.modes`, `kafka.relay`), so the canvas lines and the code use the same names.
2. The Kafka password and the dashboard ingest token are Password ENVs the owner types. The page names where each comes from
   (team thread; `cat ~/.config/kalis/ingest.token` run by the helper session) and never holds the value.
3. Deploy order: relay, correct, naive, inject, then the generator, so every consumer listens (`KALIS_OFFSET_RESET=latest`) before
   the first record is written.
4. The host live run is stopped before deploying (not after the blocks are green, as the review wrote): two fleets writing
   `kalis_gen` would mix device clocks, and two relays would post every envelope to the dashboard twice.
5. Every Kafka role prints one cumulative count line every `kafka.tally_s` seconds (30) on stderr: in, out, late, duplicates
   dropped, jumps, alerts, quarantined; the relay adds posted per stream and refused. Counts come from what the role reads and
   writes; truth and label envelopes are counted by kind only (`kalis/tally.py`).
6. Fallback when a connector cannot be published or stays red: keep the three transforms in Condense and run
   `deploy/live.sh fleet` on the host (ADR 0012), note word `tanpa-connector`.

## Consequences

- The install session grows to about an hour (three builds). The order in point 3 matters only for the first minutes of a run.
- Adding `tally_s` changed the hash of `config/kalis.json`; `docs/MEASURED.md` was regenerated with no change to any number.
- Rollback: `git revert`; the ADR 0012 page and `deploy/live.sh start` keep working.
