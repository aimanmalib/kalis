# 0036. A "Try it" page: the visitor sizes the dead zone, both pipelines answer

Status: accepted, 2026-11-29.

## Context

The live board shows the two pipelines over a fleet the visitor cannot change. A judge who doubts the result has to take
our word for the scenario, or clone the repository. The question a judge asks is simple: "what if the outage is longer,
or the backlog is messier?" The board cannot answer it.

## Decision

- A page at `/try` (nav "Try it", Malay "Cuba") with one scenario: one truck drives into a customer site, parks, loses
  coverage, and leaves while it is still out of coverage. When it reconnects it sends live positions first and then its
  backlog, oldest first, the way AIS-140 trackers send stored history packets. The visitor picks the outage length
  (slider) and whether the backlog also carries duplicates, a GPS jump (three records in a row far off the road, the
  longest jump in `scenario.json`) or a shuffled order.
- `GET /api/try` builds the disturbed records and feeds them, in arrival order, through `NaivePipeline` and
  `KalisPipeline` (the code the Condense blocks run), then scores both with `kalis.measure` against the clean track. It
  reads no Kafka and does not touch the live state. Every scenario value is in `config/web.json` `try`. The input space is
  small (outage steps × 8), so every answer is cached; bad input is a 422.
- The page shows the verdict in one line, what really happened (parked, no coverage, backlog arrival, real enter and exit
  on one strip with times), and what each pipeline told the dispatcher: each alert with its time, when it reached the
  screen, Kalis's provisional and final steps, and a verdict (correct, false alert, missed). The link keeps the settings
  (`/try?outage_s=…`). Text is in both language files; the script is `static/try.js`, loaded only on this page.
- The page shows what the engines do, including the settings where Kalis is wrong. `tools/try_sweep.py` runs every
  setting and writes `docs/TRY-SWEEP.md`: the public numbers about this page come from that file (the offline and live
  numbers stay in `docs/MEASURED.md`).

## Undo

Remove the `/try` and `/api/try` routes, `kalis/web/try_run.py`, `static/try.js`, `static/html/try.html`, the `try.*`
keys, the nav and live-page links and the `try` block in `config/web.json`.
