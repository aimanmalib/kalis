# Architecture

Kalis is one Python 3.12 package, one container image and one entry point (`python -m kalis`). The environment variable `MODE`
picks the role:

| MODE | Role | Reads | Writes |
|---|---|---|---|
| `generator` | Fallback GPS source (only when the starter kit has no continuous GPS) | `config/routes/*.geojson` | `kalis_gen` |
| `inject` | Adds dead zones, outages, duplicates, GPS jumps, clock skew and jitter; keeps the clean stream as ground truth | `kalis_gen` | `kalis_injected` (`record`, `truth`, `label`) |
| `correct` | Kalis: dedupe, per-device ordering with a watermark, jump filter, silence detection, clock skew, then geofence and trips by event time | `kalis_injected` | `kalis_out` |
| `naive` | Same engine with every correction switched off, in arrival order | `kalis_injected` | `kalis_naive_out` |
| `relay` | Posts `kalis_out`, `kalis_naive_out` and the truth side of `kalis_injected` to the dashboard (Condense has no HTTPS output) | those topics | HTTPS ingest |
| `web` | Dashboard: naive and Kalis side by side, scored against ground truth | HTTPS ingest | browser |

Inside Condense the same image is deployed once per MODE as five blocks on the team's topics on the sandbox Kafka cluster
(ADR 0017, 0025); only `web` runs on our host. `deploy/live.sh` (ADR 0011) is the host fallback for the other roles. There is no Split: `correct` and `naive` read
`kalis_injected` and drop truth and labels. Diagram: `docs/architecture.svg`. Every message uses one envelope:
`{"v":1,"kind":…,"pipeline":…,"device_id":…,"ts_event":…,"ts_emit":…,"payload":{…}}`. The correct mode never reads `kind=truth` or
`kind=label`; a test proves it.

## Modules

- `kalis/config.py`: reads `config/*.json` and UI text. `KALIS_CONFIG_DIR` points at another folder.
- `kalis/schema.py`: canonical record fields and the envelope.
- `kalis/adapter.py`: starter-kit message to canonical record, driven by `config/kit-map.json`. A message without a usable device
  id, event time or position becomes a quarantine result with a reason code instead of disappearing.
- `kalis/correct.py`: the corrector (dedupe, per-device heap and watermark, late and too_late, jump filter, silence, health).
- `kalis/timeline.py`: event-time decision ledger shared by both engines (late points re-run, provisional, final, retract, re-time on skew; arrival mode for naive).
- `kalis/geofence.py`: geofence engine (enter and exit events) on that ledger.
- `kalis/trips.py`: trip engine (start, end, distance) on that ledger.
- `kalis/skew.py`: clock skew estimate per device against the fleet baseline.
- `kalis/pipeline.py`: `MODE=correct` in one process, corrector feeding both engines, finality held while silent or settling.
  It drops every envelope that is not `kind=record` before reading its payload (ADR 0003).
- `kalis/naive.py`: `MODE=naive`, the same engines in arrival order with every correction off (ADR 0006).
- `kalis/measure.py` and `tools/measure.py`: scoring against the truth stream and the offline run that writes
  `docs/MEASURED.md` (ADR 0006). The only code that reads truth and labels.
- `kalis/modes.py` and `kalis/__main__.py`: `MODE` to entry point. A mode is registered when its slice lands; until then the
  process exits with code 2 and says so.

The canonical record is `device_id`, `ts_event` (ms UTC), `lat`, `lon`, `speed_kmh`, `heading`, `seq`, `ignition`, plus `ts_ingest`
and `src` added on arrival. Only the first four are required.

## Four house values

1. **English and Bahasa Melayu from day one.** UI text lives in `config/i18n/en.json` and `config/i18n/ms.json` with identical keys
   and placeholders (tested). English is the default; the dashboard has a language switch.
2. **Product-grade interface.** The dashboard is designed on purpose (`docs/DESIGN.md`) and checked on WebKit iPhone 13 as well as
   desktop Chromium.
3. **Change without touching code.** Engine thresholds and Kafka names are in `config/kalis.json`, the disturbance scenario in
   `config/scenario.json`, the kit message mapping in `config/kit-map.json`, geofences in `config/geofences.geojson`. Code reads them.
4. **Small modules, recorded decisions, a way back.** Each module stays under 400 lines. Decisions are in `docs/decisions/`. Rollback:
   deployments keep the previous image tag, and `config/kit-map.json` can be reverted on its own when the kit format changes.
