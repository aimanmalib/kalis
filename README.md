<p align="center"><img src="docs/brand/logo.svg" width="112" height="112" alt="Kalis"></p>
<h1 align="center">Kalis</h1>
<p align="center">
<a href="https://github.com/aimanmalib/kalis/actions/workflows/ci.yml"><img src="https://github.com/aimanmalib/kalis/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-181818" alt="MIT licence"></a>
<img src="https://img.shields.io/badge/python-3.12-181818" alt="Python 3.12">
<a href="CHANGELOG.md"><img src="https://img.shields.io/badge/release-v1.0.13-181818" alt="Release v1.0.13"></a>
<img src="https://img.shields.io/badge/Configure%202026-mobility%20hackathon-ff2f00" alt="Configure 2026 entry">
</p>
<p align="center"><b>Fleet alerts that stay correct through dead zones.</b><br><i>Amaran armada yang kekal betul walaupun lori hilang liputan.</i><br>
<a href="https://kalis.sasateguh.com"><b>Live demo</b></a> · <a href="https://kalis.sasateguh.com/try"><b>Try it yourself</b></a> · <a href="https://drive.google.com/file/d/1la3GKgN729UpfhEF589JPdu_6ku5Nmsa/view"><b>Video, 2 min 32 s</b></a> · <a href="docs/deck.pdf"><b>Slides (PDF)</b></a> · <a href="#judge-in-60-seconds">Judge in 60 seconds</a> · <a href="#measured-results">Results</a> · <a href="#limitations">Limitations</a> · <a href="#run-it">Run it</a> · <a href="#bahasa-melayu">Bahasa Melayu</a><br>
Built in Malaysia by <a href="https://aimanmalib.com">Aiman Malib</a></p>

<p align="center">On the same disturbed GPS stream, false geofence alerts fell from 1153 to 42 and missed alerts from 111 to 0, against 1391 reference events (<a href="docs/MEASURED.md">measured</a> over 5 seeds). The pipeline runs as five blocks in a Condense workspace.</p>

<p align="center"><img src="docs/images/dashboard.gif" width="800" alt="Kalis live dashboard: trucks moving on the map, naive and Kalis alert counts compared with ground truth"></p>

A dispatcher gets "Truck 12 left customer site". It did not. The truck drove into a basement loading bay, its tracker lost signal, and when it came back the tracker sent everything it had buffered at once: late, out of order, some points twice, one or two GPS jumps. A pipeline that trusts arrival order sees the truck leave and come back, and raises an alert nobody should have to check.

Kalis is one Condense transform that sits in front of a fleet pipeline and restores event time per vehicle. It drops duplicates, puts each vehicle's records back in order behind a watermark, filters impossible jumps, notices when a vehicle goes silent, and only then runs geofence and trip logic. Alerts are first marked provisional and become final once the vehicle's watermark has passed them. If late data changes the answer, Kalis withdraws the provisional alert instead of leaving a wrong one in place.

Built during Configure 2026 (28 to 29 Nov 2026), a mobility hackathon run on Condense. First commit: `23fa85b`.

## Judge in 60 seconds

1. **Live dashboard, no login:** [kalis.sasateguh.com](https://kalis.sasateguh.com). The naive pipeline and Kalis read the same disturbed stream and are scored against the same ground truth. Compare the "Missed alerts" and "False exits while a truck was silent" rows. The "Data path" strip names the five blocks, how long Kalis held records, and where the blocks run.
2. **Try it yourself:** [kalis.sasateguh.com/try](https://kalis.sasateguh.com/try). Pick how long one truck has no coverage, add duplicates, a GPS jump or a shuffled backlog, and see what each pipeline tells the dispatcher, alert by alert. Both pipelines run on the server for your settings, with the same code the Condense blocks run. Over all 168 settings the naive pipeline sends a wrong alert in 105 and Kalis in 4 ([`docs/TRY-SWEEP.md`](docs/TRY-SWEEP.md)).
3. **Condense pipeline:** organization Configure, environment Sandbox, workspace Kalis, then Pipelines. The five blocks (`kalis-gen`, `kalis-inject`, `kalis-correct`, `kalis-naive`, `kalis-relay`) run there as Condense applications built from this repository, next to `kalis_telematics_sim`, a Condense Data Simulator connector added on 28 Nov to test topic access (Kalis does not read it) ([screenshots](#where-condense-is-used)). Each block's Logs tab prints a count line every 30 s. The topics `kalis_gen`, `kalis_injected`, `kalis_out` and `kalis_naive_out` are on the Condense sandbox Kafka cluster. Only the dashboard runs on our host. Sign in at [console.condense.io](https://console.condense.io). The canvas draws no lines between the blocks: Condense draws an edge only for topic-type application variables, and these applications declare none. Each block's `MODE` picks its topics from [`config/kalis.json`](config/kalis.json) (inject: `kalis_gen` to `kalis_injected`; correct and naive: `kalis_injected` to `kalis_out` and `kalis_naive_out`; the relay reads both outputs and the ground truth in `kalis_injected`); the environment variables carry only the Kafka login and the topic prefix. The pipeline list and the Logs tabs show the flow. Condense shows each application's own version (such as v0.1.0), not this repository's release; the code of the pipeline roles has not changed since commit `1fc6305`. If your account cannot open the workspace, message the team thread (Kalis, CFG-UHYR) on the Condense Discord or write to hello@sasateguh.com.
4. **Video:** [on Google Drive](https://drive.google.com/file/d/1la3GKgN729UpfhEF589JPdu_6ku5Nmsa/view), 2 min 32 s (the same file is [`video/demo.mp4`](video/demo.mp4)): a false alert, the pipeline running in Condense, real input records, the measured results and what is simulated.
5. **Numbers:** [`docs/MEASURED.md`](docs/MEASURED.md) holds the measured results and the one command that reproduces them; the Try it page's sweep and the throughput run have their own files ([`docs/TRY-SWEEP.md`](docs/TRY-SWEEP.md), [`docs/THROUGHPUT.md`](docs/THROUGHPUT.md)), each with its command.
6. **Commit:** the submission form names the full commit SHA that was judged; the release tag `v1.0.13` points at it ([`CHANGELOG.md`](CHANGELOG.md)). The first commit is `23fa85b`.

## Who it is for

- **Dispatchers at truck fleets.** Each geofence alert is a phone call to a driver or a customer. An alert that says a truck left a customer site while it was only out of coverage is a call that should not happen, and a real exit that is missed is a customer who was not told.
- **The engineer who owns the alerting pipeline.** Kalis is one stage in front of the existing alerting. It writes the corrected records, in event-time order per vehicle, and its own provisional, final and withdrawn alerts to its own topic. The existing logic can read that topic instead of the raw one.
- **Fleets on India's AIS-140 trackers.** The protocol labels every position live (`L`) or history (`H`) and marks stored packets (`SP`) apart from normal ones ([AIS-140 protocol, Odisha State Transport Authority](https://vltd.odishatransport.gov.in/ODSTA-AIS-140_Protocol_Version_1.0.20092022.pdf)): late, buffered data is part of the standard, not an edge case. A pipeline that alerts in arrival order treats that history as live movement.
- **Anyone who bills or pays by distance.** Trips are measured on corrected event time, so a backlog that lands at once does not add kilometres. On the same input the trip distance error fell from 326.86 % to 3.81 %.

## What the demo shows

Open [kalis.sasateguh.com](https://kalis.sasateguh.com). The first screen shows a live score card next to the headline: alerts that need a manual check, missed alerts and duplicates let through, naive against Kalis. Below it, the map shows a fleet moving between depots and customer sites in Bengaluru. Two panels read the same disturbed stream: on the left a naive pipeline that processes records in arrival order, on the right Kalis. A third stream, the ground truth, is the clean data before disturbances were added, and the dashboard scores both pipelines against it with the same rules. The alert feed can be filtered to either pipeline. Each vehicle has its own page with its event time against its arrival time. The Data health page shows the clock check at work: Kalis finds the truck whose clock runs ahead and the one whose clock drifts, by comparing each with the rest of the fleet. The About page is a short guide for judges: the problem, what Kalis does, where Condense runs it, and the limits.

The demo keeps running through judging (results are due by 2 December 2026): the simulated fleet loops its routes and the disturbances keep coming. One truck's clock drifts on purpose, and the drift is capped so it stays realistic. Every five minutes a check on our server confirms that the pages answer and fresh data arrives, and alerts the owner if the map freezes. The ten slides in [`docs/deck.pdf`](docs/deck.pdf) tell the same story in order: problem, users, how Kalis decides, the Condense pipeline, the dashboard, measured results, limits and next steps.

<p align="center"><img src="docs/images/dashboard-desktop.png" width="640" alt="Kalis dashboard on desktop, first screen: the headline Same trucks. Two answers. next to a live score card where Kalis shows 0 alerts that need a manual check, 0 missed alerts and 0 duplicates let through, against the naive pipeline"> <img src="docs/images/dashboard-iphone.png" width="180" alt="Kalis dashboard on iPhone: the headline and the live score card in the first screen"></p>

The **Try it** page ([kalis.sasateguh.com/try](https://kalis.sasateguh.com/try)) hands the dead zone to you. One truck drives into a customer site, parks, loses coverage and leaves while it is still out of coverage. You set how long the outage lasts and whether the stored records also carry duplicates, a GPS jump or a shuffled order. When the truck reconnects it sends its live position first and then its backlog, oldest first, the way AIS-140 trackers send stored history packets. The server runs both pipelines over exactly those records (a sandbox outside the Condense pipeline: it reads no Kafka topic and changes nothing on the live board) and the page shows what really happened next to what each one told the dispatcher: every alert, when it reached the screen, Kalis's provisional and final steps, and whether it was right. With the default six-minute outage the naive pipeline reports the exit at the wrong time and then a second arrival that never happened; Kalis reports one arrival and one exit at the right times, about a minute after coverage returns. The link keeps your settings, so a case can be shared.

<p align="center"><img src="docs/images/try.gif" width="720" alt="Try it page, animated: the outage slider moves from no outage to six minutes. Up to four minutes both pipelines get every alert right; from four and a half minutes the naive pipeline reports the truck leaving twice, with an arrival in between that never happened, while Kalis reports one correct arrival and one correct exit. Then the stored records are shuffled: the naive pipeline sends 48 false alerts, Kalis none."></p>

## How it works

1. **Same input for both sides.** A fleet generator sends GPS records. An injector adds dead zones, short outages, duplicates, GPS jumps, clock skew and jitter, and keeps the clean copy as ground truth. The scenario lives in `config/scenario.json` and is fixed; it is never tuned to make a target pass.
2. **Correct.** Kalis keeps a small heap per vehicle and a watermark: the latest event time it trusts for that vehicle, minus an allowed lateness. Records behind the watermark are released in event time order. A record that arrives after its window closed is marked late and re-runs the decisions it touches.
3. **Fix a wrong clock.** Sorting by the device's own time is not enough when that clock is wrong. Kalis compares each truck's gap between event time and arrival with the rest of the fleet, and corrects a truck whose clock is ahead or drifting (the scenario has one of each).
4. **Decide twice.** Geofence enter and exit events and trips are computed on event time. Each one is provisional first and final once the watermark is far enough past it. A vehicle that is silent cannot produce an exit, because silence is not movement. When late data changes the answer, the withdrawal is a message too, so the dispatcher knows which alert to ignore.
5. **Never peek.** The correct mode drops every message that is not a GPS record before reading it. A test feeds it input mixed with truth and labels and checks the output does not change.

The naive pipeline is the same code with every correction switched off, so the difference on screen comes from the corrections and nothing else.

The diagram is drawn from the config that runs the pipeline (`tools/architecture_svg.py`): five blocks in the Condense workspace, the dashboard on our host.

<p align="center"><img src="docs/architecture.svg" width="720" alt="Pipeline in the Condense workspace: generator, inject, correct, naive and relay blocks passing records through Kafka topics on the Condense sandbox cluster; the relay sends results to the dashboard on our host"></p>

## Prior art, and what is new

- **GPS tracking servers** such as Traccar can filter duplicate positions, impossible jumps and future timestamps, one position at a time as it arrives. Kalis also does that, and then puts late records back in event-time order before any decision.
- **Stream processors** such as Kafka Streams and Flink can aggregate windows by event time and wait a grace period for late data. A geofence alert is not a window aggregate: it is a per-vehicle decision with state (inside or outside a site). Kalis keeps a watermark per vehicle, so one silent truck does not hold back the alerts of the others, and it can withdraw a decision when late data changes it.
- **What Kalis adds:** provisional, final and withdrawn alerts as messages a dispatcher can act on; silence that cannot produce an exit; a clock check against the rest of the fleet; and a naive baseline from the same code, scored against ground truth, so the gain is measured, not claimed.

## Where Condense is used

| Part | What runs | File |
|---|---|---|
| Kafka topics on the Condense sandbox cluster | `kalis_gen`, `kalis_injected`, `kalis_out`, `kalis_naive_out`, created once | [`tools/kafka_topics.py`](tools/kafka_topics.py), [`config/kalis.json`](config/kalis.json) |
| Kafka client (SASL login, protocol and credentials from runtime environment) | every role reads and writes Condense topics | [`kalis/kafka_io.py`](kalis/kafka_io.py) |
| One image, one entry point per role | built and published by Condense from the repository's `Dockerfile`; `MODE=inject`, `correct`, `naive` as custom transforms | [`Dockerfile`](Dockerfile), [`kalis/modes.py`](kalis/modes.py) |
| Install steps for the Condense workspace | one GitLab repo published as an Input Connector, a Transform and an Output Connector, deployed as five blocks with their own topics; each block logs a count line every 30 s | [`docs/CONDENSE.md`](docs/CONDENSE.md), [`config/condense.json`](config/condense.json), ADR [0017](docs/decisions/0017-three-applications-five-blocks.md) |
| Pipeline running in the workspace | `kalis-gen` (Input Connector) → `kalis-inject` → `kalis-correct` and `kalis-naive` (Transforms) → `kalis-relay` (Output Connector), running next to `kalis_telematics_sim`, a Condense Data Simulator connector added on 28 Nov to test topic access (Kalis does not read it) | [`config/condense.json`](config/condense.json), ADR [0025](docs/decisions/0025-blocks-run-in-condense.md) |
| Fallback only | the same five roles as containers on our host, stopped since the blocks run in Condense | [`deploy/live.sh`](deploy/live.sh), ADR [0011](docs/decisions/0011-live-run-and-relay.md) |

The workspace has no HTTPS output connector, so a small relay role carries results from Kafka to the dashboard. In a real deployment the customer's own system would read the corrected topic, and the relay would not be needed.

The pipeline list of the Kalis workspace after the install, and the Logs tab of the `kalis-correct` block with its 30-second count line (records in and out, late records, duplicates dropped, GPS jumps, alerts):

<p align="center"><img src="docs/screens/condense-pipeline.png" width="720" alt="Condense workspace Kalis, Pipelines page: kalis-gen, kalis-inject, kalis-naive, kalis-correct, kalis-relay and the workspace data simulator, all Running, none in Error"></p>
<p align="center"><img src="docs/screens/condense-logs-kalis-correct.png" width="720" alt="The kalis-correct block in Condense: a Transform, Running, built from the Kalis repository; its Logs tab shows the count line with records in, records out, late records, duplicates dropped, GPS jumps and alerts"></p>

The same Logs tab recorded on 29 Nov 2026 at 20:20 MYT, sped up: two count lines 30 s apart, after about 12 hours of running.

<p align="center"><img src="docs/screens/condense-logs-live.gif" width="720" alt="Time-lapse of the kalis-correct Logs tab in Condense: two count lines appear 30 seconds apart, records in rising from 2,638,513 to 2,640,301"></p>

Condense's own assistant, Vapr, asked for the current pipeline details at the same time, lists all six nodes Running with their type and version, and their CPU and memory use:

<p align="center"><img src="docs/screens/condense-vapr-pipeline-status.png" width="720" alt="Vapr in Condense: pipeline status for the Kalis workspace, all 6 nodes Running, 2 inputs, 3 transforms, 1 output"></p>

The block's Observability tab in Condense over the last hour: Running with one replica, CPU busy all the time, memory flat (no leak after about 12 hours):

<p align="center"><img src="docs/screens/condense-observability-kalis-correct.png" width="720" alt="Condense Observability for kalis-correct: status Running, 1 replica, CPU utilization chart over the last hour, memory utilization flat"></p>

## Configure 2026 requirements

| Requirement (event page and rules) | How Kalis meets it |
|---|---|
| Run the pipeline on Condense | Ingestion, processing and routing run as five blocks in the team's Condense workspace: an input connector, three custom transforms and an output connector, built by Condense from this repository's `Dockerfile` ([Where Condense is used](#where-condense-is-used)). Only the dashboard runs elsewhere: its live page computes no pipeline alerts, it shows what the relay block delivers and scores it against the ground truth. The Try it page is a sandbox on the same server that runs the pipeline code for settings a visitor picks; it reads no Kafka topic. |
| Solve a mobility problem | False and missed geofence alerts when trackers send buffered GPS late, out of order and twice. The user is the fleet dispatcher ([Who it is for](#who-it-is-for)). |
| Work in real time | The generator sends one record per truck per second, without end. Kalis holds each record only until its vehicle's watermark passes, and sends provisional alerts early ([How it works](#how-it-works)). |
| Stay in a sandbox | Synthetic data only: simulated trucks on stored routes, disturbances injected on purpose. No real vehicle is read or controlled. |
| Public repository, open licence, full commit SHA | MIT licence; tag `v1.0.13` on the judged commit ([`CHANGELOG.md`](CHANGELOG.md)). |
| README with setup, dependencies, configuration without secrets, data generator, how to reproduce | [Run it](#run-it), [Tests](#tests), the variable table in Run it, `config/scenario.json`, `tools/measure.py`. |
| Architecture diagram, demo video of 5 minutes or less | [`docs/architecture.svg`](docs/architecture.svg); [video](https://drive.google.com/file/d/1la3GKgN729UpfhEF589JPdu_6ku5Nmsa/view), 2 min 32 s. |
| Declarations of reuse, licences, AI tools and outside help | [Reuse, licences and outside help](#reuse-licences-and-outside-help), [AI disclosure](#ai-disclosure). |

## Judging criteria, and where to look

The rules (section 12) score five criteria. Each row points to the evidence.

| Criterion | Weight | Where to look |
|---|---|---|
| Effective use of Condense | 30 % | Five blocks running in the workspace ([screenshots](#where-condense-is-used)): an input connector, three custom transforms from one image (`MODE=inject`, `correct`, `naive`) and an output connector, all on topics of the Condense sandbox Kafka cluster under the team prefix. The [live run](#live-run-in-the-condense-workspace) was measured from those blocks. [`docs/CONDENSE.md`](docs/CONDENSE.md) |
| Mobility relevance and impact | 25 % | The dispatcher's false "left customer site" alert ([Who it is for](#who-it-is-for)); false alerts, missed alerts and duplicates compared with ground truth ([Measured results](#measured-results)) |
| Technical completeness | 20 % | The live dashboard; the Try it page runs both pipelines on demand; one command reproduces every published number (`tools/measure.py`, `tools/try_sweep.py`); [Tests](#tests) with invariants, sabotage checks and image I/O tests, the fast suite in CI on every push; [Run it](#run-it) without Kafka |
| Innovation and creativity | 15 % | A watermark per vehicle; alerts that are provisional, then final, or withdrawn when late data changes the answer; silence is not movement; the naive baseline is the same code with corrections off, so the gap can be measured |
| Presentation and clarity | 10 % | The [Try it page](https://kalis.sasateguh.com/try), where you set the outage and read each alert's verdict; [video](https://drive.google.com/file/d/1la3GKgN729UpfhEF589JPdu_6ku5Nmsa/view), [slides](docs/deck.pdf), [architecture diagram](docs/architecture.svg), the About page of the dashboard, [Limitations](#limitations) |

## Measured results

Every result number about Kalis in this repository comes from [`docs/MEASURED.md`](docs/MEASURED.md), which also prints the command that produced it; the Try it page's numbers come from [`docs/TRY-SWEEP.md`](docs/TRY-SWEEP.md) and the CPU cost from [`docs/THROUGHPUT.md`](docs/THROUGHPUT.md). Offline run of scenario S1: 20 vehicles, 120 simulated minutes at 1 Hz, 3 dead zones, seeds 1 to 5 pooled.

| Measure | Naive | Kalis (final) |
|---|---|---|
| False alerts per 100 reference events | 82.89 | 3.02 |
| Missed alerts per 100 reference events | 7.98 | 0 |
| Duplicate records let through | 14418 | 0 |
| Trip distance error | 326.86 % | 3.81 % |
| False exit alerts while a vehicle was silent | 88 | 17 |
| Alert latency p50, final (s) | 2.58 | 136.4 |

Kalis cuts false alerts from 1153 to 42 over 1391 reference events, and misses none. The price is latency: a final Kalis alert comes about two minutes after the event, which is the time it waits for late data. Provisional alerts arrive sooner (p50 17.38 s). Kalis also misses three of the targets we set before the build; they are listed under [Limitations](#limitations).

### Every setting of the Try it page

[`tools/try_sweep.py`](tools/try_sweep.py) runs all 168 settings of the [Try it page](https://kalis.sasateguh.com/try) (21 outage lengths, each with and without duplicates, a GPS jump and a shuffled backlog) and writes [`docs/TRY-SWEEP.md`](docs/TRY-SWEEP.md).

| Measure | Naive | Kalis |
|---|---|---|
| Settings with at least one wrong alert | 105 | 4 |
| False alerts, all settings | 4307 | 8 |
| Missed alerts, all settings | 12 | 0 |

The four settings where Kalis is wrong all combine a GPS jump with a 7 or 7.5-minute outage: two false alerts each, as listed in [Limitations](#limitations).

### Live run in the Condense workspace

Run `202611290044` (seed 1), with the five blocks running in the Condense workspace, recorded 107 minutes after the start. The dashboard scores what the relay delivered over a rolling window of the last 60 minutes of event time, with the same rules as the offline run. This is a snapshot; the offline table above is the reviewed result.

| Measure | Naive | Kalis |
|---|---|---|
| Reference geofence events (truth) | 135 | 135 |
| False alerts | 155 | 4 |
| Missed alerts | 18 | 0 |
| Duplicate records let through | 2541 | 0 |
| False exits while a truck was silent | 11 | 2 |

## Run it

You need Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --frozen
# the offline measurement (about 5 minutes with 3 jobs); rewrites docs/MEASURED.md
uv run --frozen python tools/measure.py --jobs 3
# the pipeline over pipes, no Kafka needed (about a minute for one seed), then the first geofence alerts
MODE=generator SEED=1 uv run --frozen python -m kalis | MODE=inject SEED=1 uv run --frozen python -m kalis \
  | MODE=correct uv run --frozen python -m kalis > out.jsonl
grep '"kind":"event"' out.jsonl | head
```

The dashboard runs locally with `MODE=web` and a replay of one seed:

```sh
PORT=8080 KALIS_INGEST_TOKEN=dev KALIS_STATE_DIR=./state MODE=web uv run --frozen python -m kalis &
KALIS_INGEST_TOKEN=dev uv run --frozen python tools/replay.py --url http://127.0.0.1:8080 --seed 1
```

Against Kafka, every role reads its settings from the runtime environment. The main ones (full list in [`docs/CONDENSE.md`](docs/CONDENSE.md)):

| Variable | Used by | Meaning |
|---|---|---|
| `MODE` | every role | `generator`, `inject`, `correct`, `naive`, `relay` or `web` |
| `KAFKA_BOOTSTRAP_SERVERS` | Kafka roles | Broker list; empty means read stdin and write stdout |
| `KAFKA_SECURITY_PROTOCOL`, `KAFKA_SASL_MECHANISM` | Kafka roles | As the cluster requires |
| `KAFKA_SASL_USERNAME`, `KAFKA_SASL_PASSWORD` | Kafka roles | The team's Kafka user |
| `KAFKA_TOPIC_PREFIX` | Kafka roles | Team prefix for topic and group names |
| `KALIS_TOPIC_IN`, `KALIS_TOPIC_OUT` | Kafka roles | Full topic names, when the topics are picked in the Condense console |
| `KALIS_LIVE` | `generator` | `1` sends in real time, without end |
| `KALIS_RELAY_URL`, `KALIS_INGEST_TOKEN` | `relay` | Dashboard address and ingest token |

Credentials are runtime environment only and never live in this repository.

## Tests

```sh
uv run --frozen pytest -q -m "not io and not pelayar"
```

GitHub Actions runs this suite on every push ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)). It covers the starter kit adapter, the injector (same seed gives the same bytes), the corrector invariants with Hypothesis, late bursts that retract a provisional alert, silent vehicles that must not exit, clock skew, the ingest API limits, and identical keys in the English and Malay text files. Tests marked `io` start a throwaway Redpanda broker and check that each role in the built image gives the same output as the same role run in-process. Tests marked `pelayar` need a browser. Those two groups run on the build host before each commit, not in CI.

## Questions a judge may ask

- **Why not just sort by the device's timestamp?** Sorting needs to know how long to wait. Kalis waits per truck, only until that truck's watermark passes, and it also drops duplicates and jumps, corrects a wrong clock and treats silence as unknown rather than as movement.
- **What does it cost?** Time. A final alert waits for late data, about two minutes by default (`finality_s` in `config/kalis.json`); a provisional alert comes first, with a p50 of 17.38 s in the offline run.
- **Does it scale?** Every record is keyed by vehicle, so a truck stays in one partition and its state stays in one instance. More partitions and more instances of the same transform carry more trucks. One Kalis process on one core handled 4943 records per CPU second on the measured scenario (JSON in and out, no broker), so it keeps up with about 4943 trucks that report once per second before the Kafka client's own cost ([`docs/THROUGHPUT.md`](docs/THROUGHPUT.md)). The Vapr screenshot above shows what the five blocks use in the workspace today.
- **What happens on a restart?** Each role keeps its state in memory and resumes from the committed Kafka offset, so decisions near a restart can repeat (see Limitations). Checkpointed state is a next step.
- **Is the data real?** No. The trucks, routes and faults are simulated, and the injector and the ground truth are in the repository so the score can be checked. Running on stored-and-forwarded records from real trackers is the first next step.

## Limitations

- Kalis misses three of the targets we set before the build, and we report them as measured: false alerts 3.02 per 100 reference events (target 1), trip distance error 3.81 % (target 2 %), false exits while a vehicle was silent 17 (target 0). On seed 1 every remaining false alert is next to a GPS jump; the jump filter is the next thing to improve, with its own regression test and a fresh measurement. The Try it page shows the same weakness: with a GPS jump inside a 7 or 7.5-minute outage, Kalis sends two false alerts ([`docs/TRY-SWEEP.md`](docs/TRY-SWEEP.md)).
- Kalis costs more CPU than the pipeline it replaces: 4943 records per CPU second against 21290 for the naive pipeline, one process on one core, offline ([`docs/THROUGHPUT.md`](docs/THROUGHPUT.md)).
- A final alert waits for late data, about two minutes by default (`finality_s` in `config/kalis.json`). Provisional alerts are there for people who cannot wait.
- Each role keeps its state in memory. After a restart it starts clean from the committed Kafka offset, so decisions near the restart can repeat.
- `config/kit-map.json` follows the starter kit's real message shape (read from ten messages of the Condense data simulator). That simulator puts vehicles at random points around the world, so the demo runs on Kalis's own route generator instead.
- The disturbances are injected, not recorded from a real fleet. The injector and the ground truth are part of the repository so anyone can check them.
- The baseline is simple on purpose: the same engines with every correction switched off. Kalis has not been measured against a pipeline that already sorts by device time.

## Challenges

- The workspace has no Split utility and no HTTP output connector. We had planned around both. `correct` and `naive` now drop truth and labels themselves, and a small relay block carries results to the dashboard.
- The Kafka user cannot create topics, and access rules only cover names with the team prefix. Topics are created once through the Kafka console, and every topic and consumer group name starts with `kalis_`.
- The cluster uses SASL without TLS. We had planned for TLS, so the security protocol is a setting and not code.
- PyPI was blocking the Condense builders during the event (organizers' notice on 28 Nov). The image already installs from wheels kept in the repository, checked by hash, so it builds with no package index ([ADR 0016](docs/decisions/0016-offline-image-build.md)).
- The first geofence engine withdrew too many alerts, some after they were already final. A rule that waits for a late burst to settle brought that down to a handful, none after final.
- Correct alerts cost time. Holding an alert until its data has settled makes it slower, so Kalis shows a provisional alert early and says when it becomes final.
- A demo that has to stay up through judging. The first live generator stopped after its scenario ended; it now loops the routes without end and a watch on the host checks that fresh data keeps arriving.

## Notes for the Condense team

What we ran into while installing on Condense v3.0.0, in case it helps the next team.

- The Deploy drawer on the Applications page did not deploy the block. Adding it from the pipeline canvas (Add, then Applications) worked.
- The canvas draws no line between blocks whose applications have no topic-type variables, so the pipeline list and each block's logs are where the flow shows.
- Descriptions of application variables stop at 45 characters.
- Connecting GitHub asks for the `repo` scope, which covers every private repository on the account. We used a separate GitLab account that holds only this repository. A grant for a single repository would remove that step.
- The sandbox has no HTTPS output connector and no Split utility. A ready HTTPS sink would replace our relay block.

## Next steps

1. Run Kalis on stored-and-forwarded records from real devices, through a Condense input connector.
2. Improve the GPS jump filter, which sits next to every remaining false alert on seed 1.
3. Tune the hold time per device type instead of one value for the fleet.
4. Checkpoint state so a restart does not repeat decisions.
5. Package the corrector as a transform any Condense fleet pipeline can put in front of its own alerting, with a field map per device family.
6. Build an incident record from the corrected stream, so a timeline holds up when someone asks what happened.

## Reuse, licences and outside help

- **Built in the window.** Everything written for this project was written during the build window, starting with commit `23fa85b`; `deploy/vendor/` holds unmodified third-party wheels so the image builds without a package index. Nothing from an earlier project is reused; the dashboard's colours and typefaces follow a style the owner already uses on other sites, and its code is new.
- **Data.** Synthetic only. The ten truck routes were fetched once from the public OSRM demo server (OpenStreetMap data, ODbL) and are stored in `config/routes/`.
- **Third-party code.** confluent-kafka (Apache-2.0), FastAPI (MIT), Uvicorn (BSD-3-Clause). For tests: pytest (MIT), Hypothesis (MPL-2.0), httpx (BSD-3-Clause). Fonts: Figtree and Geist Mono (SIL Open Font License 1.1).
- **Outside help.** The organizers created the Condense workspace and provided the Kafka login. No other person wrote code or text for this project; AI tools are covered in the AI disclosure below.

## AI disclosure

The owner directs this project and decides what it does. Claude Code (an AI coding assistant) writes the code, tests and documents under that direction. On the owner's instruction, a Claude Code session also installed the pipeline in the Condense workspace: it published the three applications and deployed the five blocks. It filled the blocks' password settings with a script that read them from files on our server; none of the passwords or tokens appears in that session's transcript or in the build logs (checked). The demo video's narration is an AI clone of the owner's own voice, and the video says so on its last card. Details: [`AI_USAGE.md`](AI_USAGE.md).

## Documentation

| Document | What it covers |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Roles, modules, message envelope, house values |
| [`docs/CONDENSE.md`](docs/CONDENSE.md) | Topics, environment, Dockerfile, install in Condense |
| [`docs/MEASURED.md`](docs/MEASURED.md) | Every published number and the command behind it |
| [`docs/TRY-SWEEP.md`](docs/TRY-SWEEP.md) | Every setting of the Try it page, both pipelines |
| [`docs/THROUGHPUT.md`](docs/THROUGHPUT.md) | Records per CPU second, one process on one core |
| [`docs/decisions/`](docs/decisions/) | Design decisions, one file each |
| [`docs/DESIGN.md`](docs/DESIGN.md) | Dashboard design brief |
| [`docs/BUILD-LOG.md`](docs/BUILD-LOG.md) | One line per work slice during the build window |
| [`CHANGELOG.md`](CHANGELOG.md) | Releases and what each one contains |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to run the checks and send a change |
| [`SECURITY.md`](SECURITY.md) | How to report a security problem |
| [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) | How we expect people to treat each other here |

## Bahasa Melayu

Kalis ialah satu transform Condense yang diletakkan di hadapan saluran data armada. Bila peranti GPS lori hilang liputan (terowong, ruang bawah tanah), ia menyimpan rekod dan menghantarnya kemudian sekali gus: lewat, tidak tertib, ada yang berganda. Saluran yang mempercayai susunan tiba akan memberi amaran palsu seperti "lori keluar dari kawasan pelanggan" padahal lori tidak bergerak.

Kalis memulihkan masa peristiwa bagi setiap kenderaan: membuang pendua, menyusun semula rekod di belakang tera air, menapis lompatan GPS yang mustahil dan mengesan bila kenderaan senyap. Amaran bermula sebagai sementara dan menjadi muktamad bila tera air sudah melepasinya; jika data lewat mengubah jawapan, amaran sementara itu ditarik balik.

Atas aliran terganggu yang sama, amaran palsu turun dari 1153 kepada 42 dan amaran yang terlepas dari 111 kepada 0, berbanding 1391 peristiwa rujukan. Lima blok saluran ini berjalan dalam ruang kerja Condense.

Papan pemuka [kalis.sasateguh.com](https://kalis.sasateguh.com) memaparkan saluran biasa dan saluran Kalis bersebelahan atas data yang sama, dinilai terhadap kebenaran dasar. Antara muka ada dalam Bahasa Inggeris dan Bahasa Melayu. Halaman [Cuba](https://kalis.sasateguh.com/try?lang=ms) membolehkan anda sendiri memilih berapa lama sebuah lori hilang liputan, dan melihat apa yang setiap saluran beritahu kepada penghantar. Demo ini terus berjalan sepanjang tempoh penjurian (keputusan selewat-lewatnya 2 Disember 2026): armada simulasi mengulang laluannya dan gangguan terus datang. Angka yang diukur ada dalam `docs/MEASURED.md`; slaid (Bahasa Inggeris) dalam [`docs/deck.pdf`](docs/deck.pdf).

## License

MIT. See [`LICENSE`](LICENSE). The image installs third-party wheels kept in `deploy/vendor/` (Apache-2.0, MIT, BSD-3-Clause, PSF-2.0; list in [`docs/CONDENSE.md`](docs/CONDENSE.md)). Map routes in `config/routes/` come from OSRM over OpenStreetMap data (ODbL).
