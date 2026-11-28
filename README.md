<p align="center"><img src="docs/brand/logo.svg" width="112" height="112" alt="Kalis"></p>
<h1 align="center">Kalis</h1>
<p align="center">
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-181818" alt="MIT licence"></a>
<img src="https://img.shields.io/badge/python-3.12-181818" alt="Python 3.12">
<img src="https://img.shields.io/badge/Configure%202026-mobility%20hackathon-ff2f00" alt="Configure 2026 entry">
</p>
<p align="center"><b>Fleet alerts that stay correct through dead zones.</b><br><i>Amaran armada yang kekal betul walaupun lori hilang liputan.</i><br>
<a href="https://kalis.sasateguh.com"><b>Live demo</b></a> · <a href="docs/deck.pdf"><b>Slides (PDF)</b></a> · <a href="video/demo.mp4"><b>Video (95 s)</b></a> · <a href="#run-it">Run it</a> · <a href="#measured-results">Results</a> · <a href="#limitations">Limitations</a> · <a href="#bahasa-melayu">Bahasa Melayu</a><br>
Built in Malaysia by <a href="https://aimanmalib.com">Aiman Malib</a></p>

<p align="center"><img src="docs/images/dashboard.gif" width="800" alt="Kalis live dashboard: trucks moving on the map, naive and Kalis alert counts compared with ground truth"></p>

A dispatcher gets "Truck 12 left customer site". It did not. The truck drove into a basement loading bay, its tracker lost signal, and when it came back the tracker sent everything it had buffered at once: late, out of order, some points twice, one or two GPS jumps. A pipeline that trusts arrival order sees the truck leave and come back, and raises an alert nobody should have to check.

Kalis is one Condense transform that sits in front of a fleet pipeline and restores event time per vehicle. It drops duplicates, puts each vehicle's records back in order behind a watermark, filters impossible jumps, notices when a vehicle goes silent, and only then runs geofence and trip logic. Alerts are first marked provisional and become final once the vehicle's watermark has passed them. If late data changes the answer, Kalis withdraws the provisional alert instead of leaving a wrong one in place.

Built during Configure 2026 (28 to 29 Nov 2026), a mobility hackathon run on Condense. First commit: `23fa85b`.

## What the demo shows

Open [kalis.sasateguh.com](https://kalis.sasateguh.com). The map shows a fleet moving between depots and customer sites in Bengaluru. Two panels read the same disturbed stream: on the left a naive pipeline that processes records in arrival order, on the right Kalis. A third stream, the ground truth, is the clean data before disturbances were added, and the dashboard scores both pipelines against it with the same rules. The alert feed can be filtered to either pipeline. Each vehicle has its own page with its event time against its arrival time. The About page is a short guide for judges and explains each number. The demo keeps running until 10 December 2026, through judging: the simulated fleet loops its routes, the disturbances keep coming, and the clock drift of the drifting truck is capped, so the map is moving whenever you open it. A watch on the host checks that the pages answer and that fresh data keeps arriving, and alerts the owner when the map freezes. The ten slides in [`docs/deck.pdf`](docs/deck.pdf) tell the same story in order: problem, users, how Kalis decides, the Condense pipeline, the dashboard, measured results, limits and next steps.

<p align="center"><img src="docs/images/dashboard-desktop.png" width="640" alt="Kalis dashboard on desktop: map of the fleet, naive and Kalis panels side by side"> <img src="docs/images/dashboard-iphone.png" width="180" alt="Kalis dashboard on iPhone"></p>

## How it works

1. **Same input for both sides.** A fleet generator sends GPS records. An injector adds dead zones, short outages, duplicates, GPS jumps, clock skew and jitter, and keeps the clean copy as ground truth. The scenario lives in `config/scenario.json` and is fixed; it is never tuned to make a target pass.
2. **Correct.** Kalis keeps a small heap per vehicle and a watermark: the latest event time it trusts for that vehicle, minus an allowed lateness. Records behind the watermark are released in event time order. A record that arrives after its window closed is marked late and re-runs the decisions it touches.
3. **Decide twice.** Geofence enter and exit events and trips are computed on event time. Each one is provisional first and final once the watermark is far enough past it. A vehicle that is silent cannot produce an exit, because silence is not movement.
4. **Never peek.** The correct mode drops every message that is not a GPS record before reading it. A test feeds it input mixed with truth and labels and checks the output does not change.

The naive pipeline is the same code with every correction switched off, so the difference on screen comes from the corrections and nothing else.

<p align="center"><img src="docs/architecture.svg" width="720" alt="Pipeline: generator, inject, correct and naive transforms on Condense Kafka topics, relay to the dashboard"></p>

## Where Condense is used

| Part | What runs | File |
|---|---|---|
| Kafka topics on the Condense sandbox cluster | `kalis_gen`, `kalis_injected`, `kalis_out`, `kalis_naive_out`, created once | [`tools/kafka_topics.py`](tools/kafka_topics.py), [`config/kalis.json`](config/kalis.json) |
| Kafka client (SASL login, protocol and credentials from runtime environment) | every role reads and writes Condense topics | [`kalis/kafka_io.py`](kalis/kafka_io.py) |
| One image, one entry point per role | `MODE=inject`, `correct`, `naive` as Condense custom transforms | [`Dockerfile`](Dockerfile), [`kalis/modes.py`](kalis/modes.py) |
| Install steps for the Condense workspace | one GitLab repo published as an Input Connector, a Transform and an Output Connector, deployed as five blocks with their own topics; each block logs a count line every 30 s | [`docs/CONDENSE.md`](docs/CONDENSE.md), [`config/condense.json`](config/condense.json), ADR [0017](docs/decisions/0017-three-applications-five-blocks.md) |
| Live run against the sandbox cluster | generator, transforms and relay as containers on our host | [`deploy/live.sh`](deploy/live.sh), ADR [0011](docs/decisions/0011-live-run-and-relay.md) |

The workspace has no HTTPS output connector, so a small relay role carries results from Kafka to the dashboard. The same relay would stand for the customer system in a real deployment.

## Measured results

Every number about Kalis in this repository comes from [`docs/MEASURED.md`](docs/MEASURED.md), which also prints the command that produced it. Offline run of scenario S1: 20 vehicles, 120 simulated minutes at 1 Hz, 3 dead zones, seeds 1 to 5 pooled.

| Measure | Naive | Kalis (final) | Target |
|---|---|---|---|
| False alerts per 100 reference events | 82.89 | 3.02 | ≤ 1 (missed) |
| Missed alerts per 100 reference events | 7.98 | 0 | ≤ 1 |
| Duplicate records let through | 14418 | 0 | 0 |
| Trip distance error | 326.86 % | 3.81 % | ≤ 2 % (missed) |
| False exit alerts while a vehicle was silent | 88 | 17 | 0 (missed) |
| Alert latency p50, final (s) | 2.58 | 136.4 | reported |

Kalis cuts false alerts from 1153 to 42 over 1391 reference events, and misses none. It misses three of its own targets, and we report that as measured. The price is latency: a final Kalis alert comes about two minutes after the event, which is the time it waits for late data. Provisional alerts arrive sooner (p50 17.38 s).

The same section of `docs/MEASURED.md` also reports a live run over the Condense sandbox Kafka cluster, kept separate from the offline result.

## Run it

You need Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --frozen
# the offline measurement (about 5 minutes with 3 jobs); rewrites docs/MEASURED.md
uv run --frozen python tools/measure.py --jobs 3
# the pipeline over pipes, no Kafka needed
MODE=generator SEED=1 uv run --frozen python -m kalis | MODE=inject SEED=1 uv run --frozen python -m kalis \
  | MODE=correct uv run --frozen python -m kalis | head
```

The dashboard runs locally with `MODE=web` and a replay of one seed:

```sh
PORT=8080 KALIS_INGEST_TOKEN=dev KALIS_STATE_DIR=./state MODE=web uv run --frozen python -m kalis &
KALIS_INGEST_TOKEN=dev uv run --frozen python tools/replay.py --url http://127.0.0.1:8080 --seed 1
```

Against Kafka, set `KAFKA_BOOTSTRAP_SERVERS` and the SASL variables listed in [`docs/CONDENSE.md`](docs/CONDENSE.md). Credentials are runtime environment only and never live in this repository.

## Tests

```sh
uv run --frozen pytest -q -m "not io and not pelayar"
```

The suite covers the starter kit adapter, the injector (same seed gives the same bytes), the corrector invariants with Hypothesis, late bursts that retract a provisional alert, silent vehicles that must not exit, clock skew, the ingest API limits, and identical keys in the English and Malay text files. Tests marked `io` start a throwaway Redpanda broker and check that each role in the built image gives the same output as the same role run in-process. Tests marked `pelayar` need a browser.

## Limitations

- Three targets are missed (false alerts, trip distance, false exits while silent). On seed 1 every remaining false alert is next to a GPS jump; the jump filter is the next thing to improve, with its own regression test and a fresh measurement.
- A final alert waits for late data, about two minutes by default (`finality_s` in `config/kalis.json`). Provisional alerts are there for people who cannot wait.
- Each role keeps its state in memory. After a restart it starts clean from the committed Kafka offset, so decisions near the restart can repeat.
- The starter kit message shape in `config/kit-map.json` is still an assumption until real kit messages are read.
- The disturbances are injected, not recorded from a real fleet. The injector and the ground truth are part of the repository so anyone can check them.
- No public CI: tests run on the build host before each commit.

## AI disclosure

The owner directs this project and decides what it does. Claude Code (an AI coding assistant) writes the code, tests and documents under that direction. If the demo video uses a narrated voice, it is an AI clone of the owner's voice, and the video says so on its last card. Details: [`AI_USAGE.md`](AI_USAGE.md).

## Documentation

| Document | What it covers |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Roles, modules, message envelope, house values |
| [`docs/CONDENSE.md`](docs/CONDENSE.md) | Topics, environment, Dockerfile, install in Condense |
| [`docs/MEASURED.md`](docs/MEASURED.md) | Every published number and the command behind it |
| [`docs/decisions/`](docs/decisions/) | Design decisions, one file each |
| [`docs/DESIGN.md`](docs/DESIGN.md) | Dashboard design brief |
| [`docs/BUILD-LOG.md`](docs/BUILD-LOG.md) | One line per work slice during the build window |

## Bahasa Melayu

Kalis ialah satu transform Condense yang diletakkan di hadapan saluran data armada. Bila peranti GPS lori hilang liputan (terowong, ruang bawah tanah), ia menyimpan rekod dan menghantarnya kemudian sekali gus: lewat, tidak tertib, ada yang berganda. Saluran yang mempercayai susunan tiba akan memberi amaran palsu seperti "lori keluar dari kawasan pelanggan" padahal lori tidak bergerak.

Kalis memulihkan masa peristiwa bagi setiap kenderaan: membuang pendua, menyusun semula rekod di belakang tera air, menapis lompatan GPS yang mustahil dan mengesan bila kenderaan senyap. Amaran bermula sebagai sementara dan menjadi muktamad bila tera air sudah melepasinya; jika data lewat mengubah jawapan, amaran sementara itu ditarik balik.

Papan pemuka [kalis.sasateguh.com](https://kalis.sasateguh.com) memaparkan saluran biasa dan saluran Kalis bersebelahan atas data yang sama, dinilai terhadap kebenaran dasar. Antara muka ada dalam Bahasa Inggeris dan Bahasa Melayu. Demo ini terus berjalan hingga 10 Disember 2026, sepanjang tempoh penjurian: armada simulasi mengulang laluannya dan gangguan terus datang. Angka yang diukur ada dalam `docs/MEASURED.md`; slaid (Bahasa Inggeris) dalam [`docs/deck.pdf`](docs/deck.pdf).

## License

MIT. See [`LICENSE`](LICENSE). The image installs third-party wheels kept in `deploy/vendor/` (Apache-2.0, MIT, BSD-3-Clause, PSF-2.0; list in [`docs/CONDENSE.md`](docs/CONDENSE.md)). Map routes in `config/routes/` come from OSRM over OpenStreetMap data (ODbL).
