"""The naive pipeline (MODE=naive, PRD 4.6): the same geofence and trip engines with every correction switched off.

Same input as Kalis (`kind=record` envelopes from `kalis-disturbed`), same adapter, same thresholds. No dedupe, no order
buffer, no jump filter, no silence hold, no clock correction, no retract: each record goes to the engines in arrival order
with `ts_event` as sent, and each decision is final the moment it fires. That is how a plain consumer behaves, and it makes
the comparison fair: one code base, one switch.

Like the corrector, it drops `truth`, `label` and every other envelope kind unread.
"""

from __future__ import annotations

import time
from typing import Any

from kalis import config
from kalis.adapter import adapt
from kalis.geofence import GeofenceEngine, load_sites
from kalis.schema import envelope
from kalis.timeline import Timeline
from kalis.trips import TripEngine

PIPELINE = "naive"


class NaivePipeline:
    def __init__(self, cfg: dict[str, Any], canonical: dict[str, Any], sites_geojson: dict[str, Any] | None = None):
        self.canonical = canonical
        geo = sites_geojson if sites_geojson is not None else config.load_json("geofences.geojson")
        self.engines: tuple[Timeline, ...] = (GeofenceEngine(cfg, load_sites(geo), PIPELINE, event_time=False),
                                              TripEngine(cfg, PIPELINE, event_time=False))
        self.clock: int | None = None

    def feed(self, env: Any) -> list[dict[str, Any]]:
        if not isinstance(env, dict) or env.get("kind") != "record":
            return []
        arrival = env.get("ts_emit")
        if not isinstance(arrival, int) or isinstance(arrival, bool):
            arrival = self.clock if self.clock is not None else int(time.time() * 1000)
        self.clock = arrival if self.clock is None else max(self.clock, arrival)
        got = adapt(env.get("payload"), self.canonical)
        dev = env.get("device_id") if isinstance(env.get("device_id"), str) else None
        if not got.ok:
            return [envelope("quarantine", PIPELINE, dev, None, self.clock, {"reason": got.reason})]
        rec = {**got.record, "ts_ingest": arrival}
        out = [envelope("record", PIPELINE, rec["device_id"], rec["ts_event"], self.clock, rec)]
        for eng in self.engines:
            out.extend(eng.add(rec, self.clock))
        return out

    def flush(self) -> list[dict[str, Any]]:
        return []  # nothing is buffered: every decision was final when it fired
