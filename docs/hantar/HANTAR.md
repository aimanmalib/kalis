# Kalis: submission text

Copy each section into the matching form field. Numbers come from `docs/MEASURED.md` only.

## Tagline

Fleet alerts that stay correct through dead zones: one Condense transform that restores event time before geofence alerts fire.

## Summary

When a truck's tracker loses signal in a tunnel or a basement, it buffers its GPS points and sends them later in one burst: late, out of order, some twice, some off by kilometres. A pipeline that trusts arrival order raises alerts like "Truck 12 left customer site" when the truck never moved. Kalis is one Condense transform that sits in front of the fleet pipeline. It drops duplicates, puts each vehicle's records back in event time order behind a watermark, filters impossible jumps and notices silence, then runs geofence and trip logic. In our offline measurement over five seeds, false alerts fell from 82.89 to 3.02 per 100 reference events, with no missed alerts.

## Description

Fleet operators run geofence alerts on live GPS. Real trackers do not deliver live GPS. When coverage drops, a tracker buffers its points and sends them later, all at once. The records arrive late, out of order, sometimes twice, and now and then with a position kilometres away. A pipeline that processes records as they land believes all of it. A truck parked in a basement loading bay "leaves" the customer site and "comes back", and a dispatcher has to check an alert that should never have been raised.

Kalis fixes the order before the alert logic sees it. It is one Python container with one entry point; an environment variable picks the role. In Condense, the same image runs as three custom transforms:

- `inject` adds dead zones, outages, duplicates, GPS jumps, clock skew and jitter to a clean fleet feed, and keeps the clean copy as ground truth.
- `correct` is Kalis. Per vehicle it keeps a small heap and a watermark, drops duplicates, releases records in event time order, filters jumps, detects silence and corrects clock skew. Geofence and trip events are provisional first and final once the watermark has passed them. If late data changes the answer, the provisional event is withdrawn.
- `naive` is the same code with every correction switched off, so the comparison is fair.

A dashboard at kalis.sasateguh.com shows both pipelines side by side on the same data and scores them against the ground truth with the same rules. Each truck has a page plotting event time against arrival time, so a burst after a dead zone is visible as a vertical line.

We measured an offline run of a fixed scenario: 20 vehicles, 120 simulated minutes at 1 Hz, 3 dead zones, five seeds. False alerts per 100 reference events fell from 82.89 (naive) to 3.02 (Kalis). Missed alerts fell from 7.98 to 0. Duplicate records let through fell from 14418 to 0. Trip distance error fell from 326.86 % to 3.81 %.

We also report what Kalis did not reach. Three of our own targets were missed: false alerts (target 1 or fewer per 100), trip distance error (target 2 %), and false exit alerts while a vehicle was silent (17 against a target of 0). The price of correctness is latency: a final Kalis alert comes a median 136.4 s after the event, because it waits for late data. The scenario was not tuned to pass.

## How we used Condense

- The team's Kafka topics on the Condense sandbox cluster carry every stream: the fleet feed, the disturbed feed with ground truth, the Kalis output and the naive output.
- The three roles (`inject`, `correct`, `naive`) are built from one Dockerfile as Condense custom transforms, deployed from our Git repository, each with its own input and output topic. Status in the workspace: <<TBD condense-install-status>>
- Before the workspace install, the same roles ran as containers on our host against the sandbox cluster; that live run is reported separately from the offline numbers.
- The workspace has no HTTPS output connector, so a small relay role carries results from Kafka to the dashboard. In a real deployment that relay stands for the customer system.
- Condense pipeline screenshot: <<TBD condense-screenshot>>

## Built with

Python 3.12, uv, confluent-kafka (SASL over TLS), FastAPI and uvicorn, Hypothesis for property tests, MapLibre GL JS, Docker, Condense (Kafka and custom transforms), Traefik on our own host. Routes from OSRM over OpenStreetMap data (ODbL).

## AI disclosure

I directed this project and made the product decisions. Claude Code, an AI coding assistant, wrote the code, tests and documents under my direction during the build window. The video narration is an AI clone of my own voice, and the video says so. Details are in `AI_USAGE.md` in the repository.

## Links

- Live demo: https://kalis.sasateguh.com
- Repository: https://github.com/aimanmalib/kalis
- Video: <<TBD youtube-url>>
- Slides: <<TBD deck-url>>
