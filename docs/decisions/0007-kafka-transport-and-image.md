# ADR 0007: Kafka transport, topic naming and the image

Status: accepted, 28 Nov 2026 MYT (plan slice P1f).

## Context

PRD 4.8 fixes one image, one entry point, six topics, the envelope and `confluent-kafka`. It assumes SASL over TLS and topic
names like `kalis-raw`. The team's Kafka login (read 28 Nov) showed a different cluster: `SASL_PLAINTEXT` with `SCRAM-SHA-512`, access rules
only on topics and groups that start with `kalis_`, no topic creation from clients (topics are made in the console), and an
organiser request to stay under ten topics. The Condense Application's own environment contract is not known yet.

## Decision

1. **Transport chosen by environment.** `KAFKA_BOOTSTRAP_SERVERS` set = Kafka (`kalis/kafka_io.py`); empty = stdin/stdout. The
   roles (`kalis/stream.py` `ROLES`) take lines and yield envelopes and do not know which transport runs them.
2. **Security protocol from the environment**, not assumed: `PLAINTEXT`, `SASL_PLAINTEXT` and `SASL_SSL` all work. Only six named
   variables reach librdkafka; console credentials in the same env file are never passed on or printed.
3. **Names.** `team_prefix` is `kalis_` and the short names are `raw`, `injected`, `disturbed`, `truth`, `out`, `naive_out`, so
   the topics are `kalis_raw` and so on (PRD's `kalis-raw` plus the prefix the access rules require). Groups are
   `kalis_transform-<mode>`. `KAFKA_TOPIC_PREFIX`, `KALIS_TOPIC_IN`, `KALIS_TOPIC_OUT` and `KALIS_GROUP` override, so a Condense
   Application with console-picked topics needs no rebuild.
4. **Delivery.** Keyed by `device_id`; producer `acks=all`; a full local queue is drained, never dropped; any failed delivery
   makes the role exit 1. Consumer offsets auto-commit (at least once). State is in memory; a restart starts clean.
5. **Idle exit** (`KALIS_IDLE_EXIT_S`, default 0 = never) flushes and exits. It exists for tests and batch replays.
6. **Image.** `python:3.12-slim` pinned by digest, `uv` pinned, `uv sync --frozen --no-dev --no-install-project`, non-root user,
   only `kalis/` and `config/` copied, `EXPOSE 8000` for `MODE=web`. Built with the host's image script.
7. **I/O test** compares each role run in the image between Redpanda topics with the same role run in-process: equal message for
   message, not only equal counts. The broker's data directory is tmpfs owned by its own user (uid 101), removed with `rm -fv`.
8. Topics on the shared cluster are not created in this slice. They are created once, when the kit's input topic is known, so
   the ten-topic budget is not spent twice.

## Consequences

- Path A (host containers on the shared cluster) is a `docker run --env-file` away; a read-only check from the image listed the
  cluster's brokers over `SCRAM-SHA-512` with no error.
- Path B uses the same image; only the environment differs.
- Without Split, `correct` and `naive` can read `kalis_injected` directly (they drop truth and labels unread); the truth stream for
  the dashboard then comes from the same topic.
