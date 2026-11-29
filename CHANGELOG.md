# Changelog

Releases are git tags on this repository. A tag never moves: if the code changes after a release, the next release gets a new tag.

## v1.0.14 (29 Nov 2026)

The commit submitted to Configure 2026. Documentation only.

### Fixed

- The submission's declaration answer fits the form's one-line Other box, which takes at most 1000 characters (measured in the live form: the v1.0.13 text was cut there). `config/hantar.json` carries that limit and the submission-page test enforces it.

## v1.0.13 (29 Nov 2026)

Documentation only: fixes from an independent red-team review.

### Fixed

- README and the submission text no longer say that each block's topics are set in its environment variables: they come from `config/kalis.json` by `MODE`, and the environment carries only the Kafka login and the topic prefix. That is also why the Condense canvas draws no lines.
- The dashboard is described as it is: its live page computes no pipeline alerts, and the Try it page is a sandbox on the same server that runs the pipeline code and reads no Kafka topic.
- `kalis_telematics_sim` is named as the Condense Data Simulator added on 28 Nov to test topic access, which Kalis does not read.
- The submission's reuse declaration lists the wheels kept in `deploy/vendor`, and its AI disclosure names every step Claude Code sessions took and who checked the result.

## v1.0.12 (29 Nov 2026)

Documentation only.

### Fixed

- The Try it GIF's description says what the naive pipeline does from a four-and-a-half-minute outage on: it reports the truck leaving twice with an arrival in between (checked against the page for 4.5 to 6 minutes); it no longer says the first exit always has the wrong time.

## v1.0.11 (29 Nov 2026)

Documentation only.

### Changed

- README shows the Try it page as an animated GIF recorded from the live site (`tools/try_gif.py`): the outage grows from none to six minutes, then the stored records are shuffled.

## v1.0.10 (29 Nov 2026)

Documentation only.

### Fixed

- README no longer says that `docs/MEASURED.md` holds every published number: the Try it page's sweep and the throughput run have their own files, and the README names them.

## v1.0.9 (29 Nov 2026)

A measured answer to "does it scale?".

### Added

- `tools/throughput.py` and `docs/THROUGHPUT.md`: one process on one core, scenario S1 seed 1, JSON in and out, no broker. Kalis handles 4943 records per CPU second, the naive pipeline 21290. README (Questions a judge may ask, Limitations) and the submission text carry it.

## v1.0.8 (29 Nov 2026)

Documentation only.

### Changed

- README header and the dashboard slide of the deck link the Try it page; the jury ZIP carries the rebuilt deck.

## v1.0.7 (29 Nov 2026)

A page where the judge makes the dead zone.

### Added

- Try it page (`/try`, Malay "Cuba"): one truck, one customer site, one dead zone the visitor sizes, with optional duplicates, a GPS jump and a shuffled backlog. The server runs the naive pipeline and Kalis (the same code the Condense blocks run) over those records and the page shows what really happened next to what each pipeline told the dispatcher, alert by alert, with a verdict for each. The link keeps the settings. English and Malay.
- `tools/try_sweep.py` and `docs/TRY-SWEEP.md`: all 168 settings of the page through both pipelines. The naive pipeline sends a wrong alert in 105 of them, Kalis in 4 (a GPS jump inside a 7 or 7.5-minute outage, two false alerts each).

## v1.0.6 (29 Nov 2026)

Documentation only.

### Added

- README: fleets on India's AIS-140 trackers (the protocol labels positions live or history and marks stored packets, with the official source); prior art and what is new; questions a judge may ask; the block's Observability tab in Condense; the Data health page as the place where the clock check shows. The submission text names AIS-140 too, and the jury ZIP carries the Observability capture.

## v1.0.5 (29 Nov 2026)

Live Condense evidence. Documentation only.

### Added

- Evidence that the pipeline is running in Condense, captured live on 29 Nov 2026 at 20:20 MYT: a time-lapse of the `kalis-correct` Logs tab (two count lines 30 s apart, after about 12 hours of running) and the answer of Condense's own assistant, Vapr, listing all six nodes Running with their CPU and memory. In the README, the submission text and the jury ZIP.

## v1.0.4 (29 Nov 2026)

Scoreboard restart fix, the rebuilt video on Google Drive and the review fixes.

### Fixed

- The live scoreboard no longer counts missed alerts after the dashboard restarts: its reference engines catch up on the trucks' state instead of reporting a parked truck as a new arrival.
- The demo video's dashboard shots were taken again from the live board (the old ones showed Kalis with missed alerts from before the scoreboard fix). The video is on Google Drive; `video/demo.mp4` is the same file.

### Changed

- README: how judges reach the Condense workspace and why its canvas has no lines, the clock check in How it works, a quickstart that writes a file instead of piping into `head`, plainer statements on reuse and outside help, and an AI disclosure that says the install passwords never appeared in the assistant's conversation (checked against the transcript and the build logs). The house hire card is off the README during judging (rules section 14).
- Submission text, slides 9 and 10, and the jury ZIP (now with the slides) follow the same wording.

## v1.0.3 (29 Nov 2026)

A live score card in the first screen, CI, About page and refreshed images.

### Added

- A live score card in the first screen of the dashboard: alerts that need a manual check, missed alerts and duplicates let through, naive against Kalis, from the same metrics as the full table. The hero's first button opens the demo video.
- GitHub Actions runs the fast test suite on every push.

### Changed

- The About page says where the five blocks run (the Condense workspace) and how to find them.
- README images, the captures in `docs/screens/` and the deck's dashboard images were taken again from the live site. The old ones dated from before the live scoreboard fix and still showed Kalis with missed alerts.
- Slide 9 lists the next step the README lists.

## v1.0.2 (29 Nov 2026)

Documentation only.

### Changed

- The demo video is on YouTube (https://youtu.be/mJO6qMt5VrM, unlisted). The README and the submission text link to it; the same file stays in `video/demo.mp4`.

## v1.0.1 (29 Nov 2026)

Documentation only: no code, configuration or measurement changed since v1.0.0.

### Changed

- README: who Kalis is for, the Configure 2026 requirements and judging criteria with where to find the evidence, the live run measured from the blocks in the Condense workspace, screenshots of the Condense pipeline list and of a block's logs, notes for the Condense team, and the targets Kalis misses moved into Limitations.
- `CHANGELOG.md`, `CODE_OF_CONDUCT.md` and `SECURITY.md` moved to the repository root, where GitHub looks for them first.
- Submission text: live numbers from the blocks in the Condense workspace and an e-mail address for workspace access. The jury ZIP also holds a PNG of the architecture diagram and a block's Logs tab.

## v1.0.0 (29 Nov 2026)

The first tagged release. Built from 28 to 29 Nov 2026; first commit `23fa85b`.

### Added

- One Python 3.12 image with five roles chosen by `MODE`: `generator`, `inject`, `correct`, `naive` and `relay`, plus `web` for the dashboard.
- Event-time correction per vehicle: duplicate removal, a reorder heap behind a watermark, late records marked and replayed, impossible jumps filtered, silence detected, clock skew corrected.
- Geofence and trip logic on event time. Alerts start provisional, become final once the watermark passes, and are withdrawn when late data changes the answer.
- A naive pipeline built from the same code with correction turned off, and a scorer that compares both with the ground truth.
- `tools/measure.py`, which writes the offline table in [`docs/MEASURED.md`](docs/MEASURED.md) for five seeds.
- The live dashboard at [kalis.sasateguh.com](https://kalis.sasateguh.com): map, naive and Kalis panels, a rolling 60-minute scoreboard, data path strip, vehicle pages and an About page for judges, in English and Malay.
- Five blocks running as applications in the Condense workspace (see [`docs/CONDENSE.md`](docs/CONDENSE.md)), with a count line every 30 s in each block's logs.
- A Dockerfile that installs from wheels kept in the repository, with no access to PyPI.
- Slides ([`docs/deck.pdf`](docs/deck.pdf)), a voiced and captioned video ([`video/demo.mp4`](video/demo.mp4)) and community files (then under `.github/`).

### Known limits

See [Limitations](README.md#limitations) in the README.
