# Running Kalis on Condense

Kalis is one container image with one entry point, `python -m kalis`. The `MODE` environment variable picks the role. In
Condense the same Application is deployed three times (`inject`, `correct`, `naive`), so it is built once.

## Pipeline

```
[Input Connector kalis-gen  MODE=generator]  ->  kalis_gen
[Custom Transform  MODE=inject]   kalis_gen       -> kalis_injected   (record, truth, label)
[Custom Transform  MODE=correct]  kalis_injected  -> kalis_out
[Custom Transform  MODE=naive]    kalis_injected  -> kalis_naive_out
[Output Connector kalis-relay  MODE=relay]  kalis_out, kalis_naive_out, truth side of kalis_injected -> dashboard /ingest/<token>/{kalis|naive|truth}
```

Four topics of our own plus `kalis_raw`, which a Condense data simulator fills with random worldwide positions (kept apart from
the backup feed). The workspace has no Split Utility and no HTTPS output connector, so `correct` and `naive` read the injected
topic and drop `truth` and `label` themselves, and the `relay` role carries results to the dashboard (ADR 0011). The sandbox
asks teams to stay under ten topics, and the Kafka user cannot create topics itself: `tools/kafka_topics.py` creates them once
through the Kafka console. Topic and consumer group names must start with the team prefix (`kalis_`), because the access rules
only cover names with that prefix.

Inside Condense the same repo is published as three applications and deployed as five blocks, one per `MODE` (ADR 0017); that is
how the demo runs (ADR 0025). `deploy/live.sh start` (`deploy/live.yaml`) runs the same roles as containers on our host; it is
the fallback and stays stopped while the blocks run in Condense, because two fleets would write to the same topics.

## Message format

Every message is one JSON object in UTF-8, keyed by `device_id` (so one device stays in one partition, in order):

```json
{"v": 1, "kind": "record", "pipeline": "kalis", "device_id": "truck-03", "ts_event": 1795800000000,
 "ts_emit": 1795800001200, "payload": {"lat": 3.0738, "lon": 101.5183, "speed_kmh": 42.0}}
```

`kind` is one of `record`, `truth`, `label`, `event`, `trip`, `health`, `quarantine`. The corrector and the naive pipeline drop `truth` and `label` without reading them, so no Split rule is needed (a test feeds them mixed input and checks the output is unchanged).

The starter kit's own message shape is mapped to the canonical record by `config/kit-map.json`. A message that cannot be mapped
becomes a `quarantine` envelope with a reason; the stream never stops on a bad message.

## Environment

Set at deploy time only. Nothing here is stored in the repository or printed in logs.

| Variable | Needed | Meaning |
|---|---|---|
| `MODE` | always | `generator`, `inject`, `correct`, `naive`, `web` or `relay` |
| `KAFKA_BOOTSTRAP_SERVERS` | for Kafka | Broker list. When it is empty the role reads stdin and writes stdout instead |
| `KAFKA_SECURITY_PROTOCOL` | for Kafka | `PLAINTEXT`, `SASL_PLAINTEXT` or `SASL_SSL`, as the cluster requires |
| `KAFKA_SASL_MECHANISM` | with SASL | For example `SCRAM-SHA-512` |
| `KAFKA_SASL_USERNAME`, `KAFKA_SASL_PASSWORD` | with SASL | The team's Kafka user (not the console login) |
| `KAFKA_SSL_CA_LOCATION` | optional | CA bundle path when the cluster uses a private CA |
| `KAFKA_TOPIC_PREFIX` | optional | Team prefix; overrides `team_prefix` in `config/kalis.json` |
| `KALIS_TOPIC_IN`, `KALIS_TOPIC_OUT` | optional | Full topic names, when the Application's topics are picked in the console |
| `KALIS_GROUP` | optional | Consumer group; default is prefix + `transform-<mode>` |
| `KALIS_IDLE_EXIT_S` | optional | Seconds without input before the role flushes and exits; `0` (default) streams until stopped |
| `KALIS_OFFSET_RESET` | optional | `earliest` or `latest`: where a new consumer group starts (a live run uses `latest`) |
| `KALIS_LIVE` | optional | `1`: the generator starts at the current minute and sends in real time (`config/kalis.json` `live`) |
| `KALIS_RELAY_URL`, `KALIS_INGEST_TOKEN` | relay | Dashboard base URL and ingest token for `MODE=relay` |
| `KALIS_RELAY_USER_AGENT` | optional | HTTP User-Agent of the relay; default `kalis-relay/<version> (+<dashboard URL>)`. Cloudflare refuses the default Python agent |
| `SEED` | optional | Scenario seed for `generator` and `inject`; default is the first seed in `config/scenario.json` |

Topic names, the mode to topic wiring and client tuning live in `config/kalis.json` under `kafka`. Changing a topic is a config
change, not a code change.

## The Dockerfile

`FROM` (python 3.12 slim, pinned by digest), `WORKDIR`, `COPY`, `RUN`, `EXPOSE 8000`, `CMD ["python", "-m", "kalis"]`.
The build needs no package index: every runtime wheel is in `deploy/vendor/`, pinned with sha256 in `deploy/requirements.txt`
(exported from `uv.lock`), and installed with `pip install --no-index --require-hashes`. `docker build --network=none .` works
once the base image is present. After a lock change run `uv run --frozen python tools/vendor_wheels.py` (ADR 0016).
The image runs as a non-root user and carries only `kalis/`, `config/` and `static/`.

Vendored wheels and their licences: `confluent-kafka` and `opentelemetry-api` (Apache-2.0); `fastapi`, `pydantic`,
`pydantic-core`, `anyio`, `annotated-doc`, `annotated-types`, `typing-inspection` (MIT); `uvicorn`, `starlette`, `click`,
`idna` (BSD-3-Clause); `typing-extensions` (PSF-2.0).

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

The owner installs Kalis with a step-by-step page rendered from config (`uv run --frozen python tools/condense_page.py`,
ADR 0008, Path B in ADR 0012, three applications in ADR 0017). Every value on it (GitLab repo, applications, topics, ENVs,
versions, host commands) comes from `config/kalis.json` and `config/condense.json`, so the page and the code cannot disagree on
a topic name. One repo is published three times and runs as five blocks:

| Block | Application (Publish as) | MODE | Reads | Writes |
|---|---|---|---|---|
| Fleet | `kalis-gen` (Input Connector) | `generator`, `KALIS_LIVE=1` | none | `kalis_gen` |
| Disturb | `kalis` (Transform) | `inject` | `kalis_gen` | `kalis_injected` |
| Correct | `kalis` (Transform) | `correct` | `kalis_injected` | `kalis_out` |
| Baseline | `kalis` (Transform) | `naive` | `kalis_injected` | `kalis_naive_out` |
| Relay | `kalis-relay` (Output Connector) | `relay` | `kalis_out`, `kalis_naive_out`, `kalis_injected` | dashboard HTTPS |

The Kafka password and the dashboard ingest token are Password ENVs the owner types; neither is on the page. Each block prints
one count line every 30 s to its Logs tab (in, out, late, duplicates dropped, jumps, alerts, quarantined). If a connector cannot
be published, the three transforms stay in Condense and the fleet and relay run on the host (`bash deploy/live.sh fleet`).

## Limits

- A role keeps its state in memory. After a restart it starts clean and resumes from the committed offset, so decisions near the
  restart can repeat.
- On stop or idle exit the role flushes what it holds, which finalises decisions early. In streaming use, leave
  `KALIS_IDLE_EXIT_S` at `0`.
- `config/kit-map.json` maps the data simulator's real message shape (`vehicleId`, `timestamp` in seconds, `ignition` as
  `on`/`off`; ten sample messages in `tests/fixtures/kit-samples.jsonl`). The kit sends no heading or sequence number.
