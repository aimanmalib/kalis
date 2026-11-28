# Running Kalis on Condense

Kalis is one container image with one entry point, `python -m kalis`. The `MODE` environment variable picks the role. In
Condense the same Application is deployed three times (`inject`, `correct`, `naive`), so it is built once.

## Pipeline

```
[Input: starter kit or MODE=generator]  ->  kalis_raw
[Custom Transform  MODE=inject]   kalis_raw        -> kalis_injected   (record, truth, label)
[Split Utility     kind == record] kalis_injected  -> kalis_disturbed (primary) | kalis_truth (secondary)
[Custom Transform  MODE=correct]  kalis_disturbed  -> kalis_out
[Custom Transform  MODE=naive]    kalis_disturbed  -> kalis_naive_out
[Output: HTTPS]  kalis_out, kalis_naive_out, kalis_truth -> https://kalis.sasateguh.com/ingest/<token>/{kalis|naive|truth}
```

Six topics. The sandbox asks teams to stay under ten, and the Kafka user cannot create topics itself, so they are created once in
the Kafka console. Topic and consumer group names must start with the team prefix (`kalis_`), because the access rules only cover
names with that prefix.

## Message format

Every message is one JSON object in UTF-8, keyed by `device_id` (so one device stays in one partition, in order):

```json
{"v": 1, "kind": "record", "pipeline": "kalis", "device_id": "truck-03", "ts_event": 1795800000000,
 "ts_emit": 1795800001200, "payload": {"lat": 3.0738, "lon": 101.5183, "speed_kmh": 42.0}}
```

`kind` is one of `record`, `truth`, `label`, `event`, `trip`, `health`, `quarantine`. The Split Utility routes on `kind` only.
The corrector and the naive pipeline drop `truth` and `label` without reading them, so they stay correct even if a Split rule
is missing (a test feeds them mixed input and checks the output is unchanged).

The starter kit's own message shape is mapped to the canonical record by `config/kit-map.json`. A message that cannot be mapped
becomes a `quarantine` envelope with a reason; the stream never stops on a bad message.

## Environment

Set at deploy time only. Nothing here is stored in the repository or printed in logs.

| Variable | Needed | Meaning |
|---|---|---|
| `MODE` | always | `generator`, `inject`, `correct`, `naive` or `web` |
| `KAFKA_BOOTSTRAP_SERVERS` | for Kafka | Broker list. When it is empty the role reads stdin and writes stdout instead |
| `KAFKA_SECURITY_PROTOCOL` | for Kafka | `PLAINTEXT`, `SASL_PLAINTEXT` or `SASL_SSL`, as the cluster requires |
| `KAFKA_SASL_MECHANISM` | with SASL | For example `SCRAM-SHA-512` |
| `KAFKA_SASL_USERNAME`, `KAFKA_SASL_PASSWORD` | with SASL | The team's Kafka user (not the console login) |
| `KAFKA_SSL_CA_LOCATION` | optional | CA bundle path when the cluster uses a private CA |
| `KAFKA_TOPIC_PREFIX` | optional | Team prefix; overrides `team_prefix` in `config/kalis.json` |
| `KALIS_TOPIC_IN`, `KALIS_TOPIC_OUT` | optional | Full topic names, when the Application's topics are picked in the console |
| `KALIS_GROUP` | optional | Consumer group; default is prefix + `transform-<mode>` |
| `KALIS_IDLE_EXIT_S` | optional | Seconds without input before the role flushes and exits; `0` (default) streams until stopped |
| `SEED` | optional | Scenario seed for `generator` and `inject`; default is the first seed in `config/scenario.json` |

Topic names, the mode to topic wiring and client tuning live in `config/kalis.json` under `kafka`. Changing a topic is a config
change, not a code change.

## The Dockerfile

`FROM` (python 3.12 slim, pinned by digest), `WORKDIR`, `COPY`, `RUN`, `EXPOSE 8000`, `CMD ["python", "-m", "kalis"]`.
Dependencies are installed from `uv.lock`. The image runs as a non-root user and carries only `kalis/` and `config/`.

## Running the same image outside Condense

Against the team's topics on the shared cluster (credentials in a local env file that is never committed):

```sh
docker run --rm --cpus 0.5 --env-file ~/.config/kalis/kafka.env -e MODE=correct kalis:dev
```

Without Kafka, the roles chain over pipes:

```sh
MODE=generator SEED=1 python -m kalis | MODE=inject SEED=1 python -m kalis | MODE=correct python -m kalis
```

## Tests

`tests/test_kafka_io.py` checks the transport without a broker. `tests/test_kafka_redpanda.py` (marker `io`) starts a throwaway
Redpanda broker, runs each role in the built image between real topics and checks that the output equals the same role run
in-process, message for message:

```sh
uv run --frozen pytest -q -m io -s tests/test_kafka_redpanda.py
```

## Installing it in Condense

The owner installs the Application with a step-by-step page rendered from config (`uv run --frozen python tools/condense_page.py`,
ADR 0008). Every value on it (topics, ENVs, version, Split rule, output URLs) comes from `config/kalis.json` and
`config/condense.json`, so the page and the code cannot disagree on a topic name.

## Limits

- A role keeps its state in memory. After a restart it starts clean and resumes from the committed offset, so decisions near the
  restart can repeat.
- On stop or idle exit the role flushes what it holds, which finalises decisions early. In streaming use, leave
  `KALIS_IDLE_EXIT_S` at `0`.
- The starter kit's message shape and the Application's exact environment contract are still assumptions until the kit is read
  (`config/kit-map.json` says `"assumed": true`).
