# Kalis: submission text

One section per field of the submission form (the Configure 2026 Microsoft Form, five pages). Numbers come from `docs/MEASURED.md` only.
A slot still open is marked TBD between double angle brackets and is filled once the fact exists (video upload).

## Project title

Kalis: fleet alerts that stay correct through dead zones

## Tagline

Fleet alerts that stay correct through dead zones: a Condense transform that restores event time before geofence alerts fire.

## Key focus area

Geofencing & Real-Time Alerts

## Summary

Telematics devices store GPS when there is no signal and send it later: late, twice, or out of order. A pipeline that trusts arrival order raises alerts for things that never happened. Kalis is a Condense transform that puts every record back at the moment it happened before geofence and trip logic runs.

## Target user

The dispatcher at a truck fleet, who calls a driver or a customer each time a geofence alert fires. Behind that screen, the platform engineer who owns the alerting pipeline and wants one stage to put in front of it. In India, trackers built to the AIS-140 standard label each position live (L) or history (H) and mark stored packets apart from normal ones (AIS-140 protocol, Odisha State Transport Authority: https://vltd.odishatransport.gov.in/ODSTA-AIS-140_Protocol_Version_1.0.20092022.pdf), so late, buffered data is part of the standard. A pipeline that alerts in arrival order treats that history as live movement.

## Description

### The mobility problem

A truck drives into a basement loading bay, under a flyover or along a rural stretch with no signal. The device keeps recording. When coverage returns it sends everything at once: minutes of positions in one burst, some repeated, some out of order, now and then a jump of a few kilometres or a clock that is badly off.

A pipeline that handles records as they arrive sees the truck leave a customer site while it is only silent, then enter and leave again when the burst lands. The dispatcher gets alerts for things that never happened and misses some that did.

I measured it. 20 simulated trucks in Bengaluru, 2 hours, 3 dead zones, 5 seeds. The true number of geofence events was 1391. The arrival-order pipeline raised 2433. Of those, 1153 were false, and it missed 111 real ones. It let 14418 duplicate records through, and its trip distances were off by 326.86 %. Someone has to check each alert by hand, and a fleet that bills by the kilometre bills wrong.

### The solution

Kalis sits between the raw telemetry topic and whatever reads it. For each truck it removes duplicates, holds records for a short time and releases them in the order they happened, drops GPS jumps no truck could drive, notices when a truck has gone silent, and works out a wrong device clock.

Alerts come out in two steps. A provisional alert goes out early. It becomes final once the data behind it has settled. If late data proves an alert wrong, Kalis withdraws it and says so.

On the same input as above, Kalis raised 1433 alerts against 1391 true ones: 42 false, 0 missed, 0 duplicates let through, trip distance off by 3.81 %. The live dashboard shows what the two pipelines running in Condense send, side by side, and scores both against ground truth, so you can watch the gap.

You can also make the dead zone yourself. On the dashboard's Try it page (https://kalis.sasateguh.com/try) you pick how long one truck has no coverage and whether its stored records also carry duplicates, a GPS jump or a shuffled order. The server runs both pipelines over exactly those records, with the same code the Condense blocks run, and the page shows what really happened next to what each pipeline told the dispatcher, alert by alert. This page is a sandbox on the dashboard server, outside the Condense pipeline: it reads no Kafka topic and changes nothing on the live board. Over all 168 settings the arrival-order pipeline sent a wrong alert in 105 and Kalis in 4.

## How we used Condense

Everything from the simulated vehicles to the dashboard's input runs in my Condense workspace, Kalis (Condense v3.0.0). Three custom applications, loaded into the Condense IDE from one repository and built by Condense from its Dockerfile, run as five deployments:

1. kalis-gen, an input connector. 20 simulated trucks on Bengaluru routes, one record per truck per second, into kalis_gen.
2. kalis as a transform with MODE=inject. It adds the dead zones, duplicates, jumps and clock errors, and keeps the clean copy as ground truth. Output: kalis_injected.
3. kalis as a transform with MODE=correct. This is Kalis: the corrector plus the geofence and trip engines. Output: kalis_out.
4. kalis as a transform with MODE=naive. The same engines, in arrival order, with every correction off. Output: kalis_naive_out.
5. kalis-relay, an output connector. It posts both outputs and the ground truth to the dashboard over HTTPS.

The stages only talk through topics on the Condense-managed Kafka cluster. Every message is keyed by vehicle, so one truck stays in one partition and in order. The Kafka password and the dashboard token are Password variables in Condense. They are not in the repository.

The workspace has no Split utility and no HTTP output connector, so I did both in my own code: the corrector and the naive pipeline read the same topic and drop ground-truth messages themselves (a test proves the corrector never reads them), and the relay is my own connector.

Only the dashboard runs outside Condense, on my own server. Its live page computes no pipeline alerts: it shows what the relay block delivers from Condense and scores it against the ground-truth stream. The one exception is the Try it page, a sandbox that runs the same pipeline code on that server for a dead zone the visitor sizes; it reads no Kafka topic and feeds nothing back.

Condense's own assistant, Vapr, asked for the current pipeline details on 29 Nov 2026, reports all six nodes Running (2 inputs, 3 transforms, 1 output) with their CPU and memory use. Its answer and a recording of a block's Logs tab are in the ZIP.

Measured from these five blocks while they ran in the workspace (run 202611290044, 107 minutes after the start, last 60 minutes of event time): out of 135 reference events, the naive pipeline raised 155 false alerts and missed 18; Kalis raised 4 false alerts and missed none. The offline table over 5 seeds in the repository is the reviewed result.

## Challenges

- No Split utility and no HTTP output in the workspace. I had planned around both. The pipeline now needs neither.
- The Kafka user cannot create topics. I create them once through the Kafka console and keep every name under my team prefix.
- The cluster uses SASL without TLS. I had planned for TLS, so the protocol is a setting and not code.
- Too many withdrawn alerts. My first geofence engine withdrew hundreds of alerts on a single run, many of them after they were already final. A rule that waits for a late burst to settle brought that down to a handful, none after final.
- Correct alerts cost time. Holding an alert until its data has settled makes it slower. I show a provisional alert early and say when it becomes final.

## Limitations

- All vehicle data is simulated: generated trucks on stored Bengaluru routes, with faults injected on purpose so the result can be scored against ground truth. No real fleet has run through Kalis.
- Kalis missed three of its own targets. False alerts: 3.02 per 100 true events (target 1). Trip distance error: 3.81 % (target 2 %). False exits while a truck was silent: 17 (target 0). I report them as measured and did not tune the scenario.
- Kalis costs more CPU than the pipeline it replaces: one process on one core handled 4943 records per CPU second, the arrival-order pipeline 21290 (offline, JSON in and out, no broker). That is still about 4943 trucks reporting once per second for each core, and more partitions and instances carry more.
- Kalis is slower than the pipeline it replaces. Half of its provisional alerts arrive within 17.38 seconds, and half of its final alerts within 136.4 seconds. The arrival-order pipeline takes 2.58 seconds.
- On the Try it page, a GPS jump inside a 7 or 7.5-minute outage still gets two false alerts past Kalis (4 of the 168 settings). The jump filter is the next thing to improve.
- The baseline is simple on purpose: the same engines with every correction switched off. I have not measured Kalis against a pipeline that already sorts by device time.
- Each stage keeps its state in memory. After a restart it starts clean, and decisions near the restart can repeat.
- The live dashboard covers only its current window. The reviewed numbers are in the measurement file in the repository, with the command that produced them.

## Next steps

1. Run Kalis on stored-and-forwarded records from real devices, through a Condense input connector.
2. Improve the GPS jump filter, which sits next to every remaining false alert on seed 1.
3. Tune the hold time per device type instead of one value for the fleet.
4. Checkpoint state so a restart does not repeat decisions.
5. Package the corrector as a transform any Condense fleet pipeline can put in front of its own alerting, with a field map per device family.
6. Build an incident record from the corrected stream, so a timeline holds up when someone asks what happened.

## Built with

Python 3.12 with confluent-kafka (librdkafka). One Docker image, role picked by MODE. Condense custom applications on the Condense-managed Kafka cluster (SASL login). FastAPI and server-sent events for the dashboard, plain HTML, CSS and JavaScript with an SVG map and no map tiles. pytest and Hypothesis for tests. Routes from OSRM on OpenStreetMap data.

## Declarations

Built in the window. Everything written for this project was written during the build window; deploy/vendor holds unmodified third-party wheels so the image builds without a package index. The first commit is 23fa85b, 28 November 2026, 00:35 IST. Nothing from an earlier project is reused. The dashboard's colours and typefaces follow a style I already use on my other sites; its code is new.

Data. Synthetic only. The ten truck routes were fetched once from the public OSRM demo server (OpenStreetMap data, ODbL) and are stored in config/routes.

Third-party code. confluent-kafka (Apache-2.0), FastAPI (MIT), Uvicorn (BSD-3-Clause), and their dependencies kept as wheels in deploy/vendor: pydantic, pydantic-core, anyio, annotated-types, annotated-doc, typing-inspection, h11 (MIT), starlette, click, idna (BSD-3-Clause), typing-extensions (PSF-2.0), opentelemetry-api (Apache-2.0). For tests: pytest (MIT), Hypothesis (MPL-2.0), httpx (BSD-3-Clause). Fonts: Figtree and Geist Mono (SIL Open Font License 1.1). Licence of this project: MIT.


Outside help. None. The organizers posted my Kafka login in my team thread on Discord.

## AI disclosure

I chose to enter with this problem and I decide what is submitted. The idea and the written plan were drafted with Claude before the build window and approved by me; no code existed before the window opened. Claude Code (Anthropic) then wrote the code, the tests, the documents and the dashboard from that plan; automated gates and a separate Claude session reviewed each slice of work before it was accepted. On my instruction, a Claude Code session also installed the pipeline in my Condense workspace: it built and published the three applications, deployed the five blocks, filled their password settings with a script that read them from files on my server (none of the passwords or tokens appears in that session's transcript or in the build logs, checked by searching them), and took the Condense screenshots. Claude Code sessions also made the repository public, uploaded the video, asked Condense's Vapr assistant for the pipeline status and, on my written instruction, filled in and submitted this form; AI_USAGE.md lists every step. The result was checked by the test suite (in CI on every push), the measurement run in the repository (it can be rerun with one command), the sabotage checks listed in the build log and that separate review session. The video narration is an AI clone of my own voice, made with ElevenLabs. This write-up was drafted with Claude.

## Judge access to the Condense pipeline

Condense: sign in at https://console.condense.io, then organization Configure, environment Sandbox, workspace Kalis, then Pipelines. The organizers created this workspace for my team. The canvas draws no lines between the blocks: Condense draws an edge only for topic-type application variables, and my applications declare none. Each block's MODE variable picks its topics from config/kalis.json in the repository (inject: kalis_gen to kalis_injected; correct and naive: kalis_injected to kalis_out and kalis_naive_out; the relay reads both outputs and the ground truth in kalis_injected); the environment variables carry only the Kafka login and the topic prefix. The pipeline list and each block's Logs tab (a running count line) show the flow. Condense shows each application's own version (such as v0.1.0), not the repository's release; the code of the pipeline roles has not changed since commit 1fc6305.

Kafka: my team's topics are kalis_gen, kalis_injected, kalis_out and kalis_naive_out. kalis_raw is filled by kalis_telematics_sim, a Condense Data Simulator connector I added on 28 November 2026 to test topic access; Kalis does not read it, because its positions are random points around the world.

Live dashboard, no login: https://kalis.sasateguh.com

Try it yourself, no login: https://kalis.sasateguh.com/try (set the outage, see both pipelines' alerts).

The Condense applications build from a private GitLab mirror of the public GitHub repository, with the same commits. I used a separate GitLab account that holds only this repository, because the GitHub connection in Condense asks for access to all private repositories on the account.

No password is in this form or in the repository. If your account cannot open the workspace, or you need another kind of access, message me in my team thread (Kalis, CFG-UHYR) on the Condense Discord or write to hello@sasateguh.com, and I will arrange it the same day.

## Links

- Live app: https://kalis.sasateguh.com
- Try it yourself: https://kalis.sasateguh.com/try
- Repository: https://github.com/aimanmalib/kalis
- Commit: the full commit id entered in the submission form, which is the last commit of the build
- Video: https://drive.google.com/file/d/1la3GKgN729UpfhEF589JPdu_6ku5Nmsa/view
- Architecture diagram: https://github.com/aimanmalib/kalis/blob/main/docs/architecture.svg
- Slides: https://github.com/aimanmalib/kalis/blob/main/docs/deck.pdf
