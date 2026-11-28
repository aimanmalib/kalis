"""The Kalis pipeline in one process: corrector (PRD 4.4) feeding the geofence and trip engines (PRD 4.5).

`MODE=correct` runs this. Corrected records go to the engine as they leave the corrector (late ones re-run it); after each
input, the devices it touched get a finality check against the corrector's watermark and silence.

A device is *settling* while late records keep arriving (a burst after a dead zone, newest first): until it has been in
order for `allowed_lateness_s` of processing time, its decisions change quietly and are announced once, when it settles,
instead of one retract per late record (ADR 0004).

When the corrector changes a device's clock correction, its records start carrying a new `skew_s`; before the first such
record reaches the engines, their not-yet-final points of that device are moved by the same amount (ADR 0005).
"""

from __future__ import annotations

from typing import Any

from kalis import config
from kalis.correct import PIPELINE, Corrector
from kalis.geofence import GeofenceEngine, load_sites
from kalis.timeline import Timeline
from kalis.trips import TripEngine


class KalisPipeline:
    def __init__(self, cfg: dict[str, Any], canonical: dict[str, Any], sites_geojson: dict[str, Any] | None = None):
        self.corrector = Corrector(cfg, canonical)
        geo = sites_geojson if sites_geojson is not None else config.load_json("geofences.geojson")
        self.geofence = GeofenceEngine(cfg, load_sites(geo), PIPELINE, event_time=True)
        self.trips = TripEngine(cfg, PIPELINE, event_time=True)
        self.engines: tuple[Timeline, ...] = (self.geofence, self.trips)
        self.settle_ms = int(cfg["allowed_lateness_s"] * 1000)
        self.last_late: dict[str, int] = {}
        self.skew_seen: dict[str, float] = {}

    def settling(self, device_id: str, now: int) -> bool:
        last = self.last_late.get(device_id)
        return last is not None and now - last <= self.settle_ms

    def feed(self, env: Any) -> list[dict[str, Any]]:
        return self._after(self.corrector.feed(env), final=False)

    def flush(self) -> list[dict[str, Any]]:
        return self._after(self.corrector.flush(), final=True)

    def _after(self, outs: list[dict[str, Any]], final: bool) -> list[dict[str, Any]]:
        now = self.corrector.clock or 0
        result: list[dict[str, Any]] = []
        touched: dict[str, None] = {}
        for env in outs:
            result.append(env)
            if env["kind"] == "record":
                rec = env["payload"]
                dev = rec["device_id"]
                if rec.get("order") == "late":
                    self.last_late[dev] = now
                publish = not self.settling(dev, now)
                skew = float(rec.get("skew_s") or 0.0)
                was = self.skew_seen.get(dev, 0.0)
                if skew != was:
                    self.skew_seen[dev] = skew
                    for eng in self.engines:
                        result.extend(eng.shift(dev, int(round((was - skew) * 1000)), now, publish=publish))
                for eng in self.engines:
                    result.extend(eng.add(rec, now, publish=publish))
            if env["kind"] in ("record", "health") and env["device_id"]:
                touched[env["device_id"]] = None
        if final:
            for eng in self.engines:
                result.extend(eng.flush(now))
            return result
        for dev in touched:
            hold = self.corrector.silent_since(dev) is not None or self.settling(dev, now)
            for eng in self.engines:
                result.extend(eng.finalize(dev, self.corrector.watermark(dev), hold, now))
        return result
