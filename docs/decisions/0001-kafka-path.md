# ADR 0001: Kafka path (A, B or local replay)

Status: accepted, 28 Nov 2026 06:55 MYT (build window hour 4). Revisit when the starter kit, Kafka login or Git decision arrives.

## Context

Kalis runs as one Condense Application deployed three times with a different `MODE` (`inject`, `correct`, `naive`). There are
three ways to get messages through it:

- **Path B (target):** the three transforms run inside Condense as a Custom Transform built from this repository. Needs a Git
  connection from the Condense workspace.
- **Path A (development and fallback):** the same image runs as containers on our host against the team's topics on the shared
  Condense-managed Kafka cluster (SASL over TLS, credentials from runtime environment only).
- **Local replay:** the same image against a throwaway local Redpanda broker.

What we know at decision time:

- No starter kit, no Kafka login and no Git decision have reached us yet.
- The official rules (Configure 2026 Official Rules v1.1, sections 7, 8 and 12) say every team gets a login to the Kafka management
  portal with an ACL on resources that start with the team prefix; the core pipeline must run on Condense; an offline or batch-only
  entry, or a Condense part shown only by screenshots, is not allowed; entries are first checked for "the pipeline runs on Condense".
- Bringing your own Kafka needs approval before kickoff, which we do not have.

## Decision

1. Build and test against **local Redpanda** now (`--tmpfs`, removed after each run). It is a test harness, never the judged pipeline.
2. Switch the host containers to **Path A** as soon as a Kafka login arrives. Topic names, consumer group and team prefix live in
   `config/`, so the switch is a config change.
3. Aim for **Path B** for the judged demo. The owner installs it in Condense in about 45 minutes using a step-by-step page.
4. Local replay alone is not a valid entry under the rules. If neither A nor B exists, the README and dashboard label the stream
   "offline replay" honestly and the owner is told that this blocks eligibility.

## Consequences

- One image and one I/O test suite serve all three paths.
- The kit adapter (`config/kit-map.json`) is written so the real message format can be dropped in without code changes.
- The README states which path was actually running when the demo video was recorded.
