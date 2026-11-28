"""Geofence engine by event time (PRD 4.5): ENTER / EXIT, provisional -> final, or retracted when late data changes them.

Input: canonical records (the corrector's `record` payloads, or raw records for the naive pipeline). Records with
`quality=jump` are never used.

Each point gets one vote per site: `in` (inside the shape), `out` (further than `geofence_buffer_m` beyond its edge) or no
vote (inside the buffer ring, so a truck parked on the fence does not flap). A site flips after `geofence_enter_records`
`in` votes in a row (ENTER) or `geofence_exit_records` `out` votes in a row (EXIT); the event time is the first point of
that run. ADR 0004.

Event time, late points, finality, retracts and the naive arrival mode come from `kalis.timeline.Timeline`, shared with
the trip engine: same votes, same thresholds, same state machine in both pipelines.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from kalis.geo import haversine_m, polygon_signed_distance_m
from kalis.timeline import Decision, Fired, Timeline

IN, OUT, NONE = 1, -1, 0
# per-site state: (inside, run length, event time of the run's first point)
_State = tuple[tuple[bool, int, int], ...]


@dataclass(frozen=True)
class Site:
    id: str
    cls: str
    shape: str  # "circle" | "polygon"
    lat: float
    lon: float
    radius_m: float = 0.0
    ring: tuple[tuple[float, float], ...] = ()

    def box(self, margin_m: float) -> tuple[float, float, float, float]:
        """(min lat, max lat, min lon, max lon) of the shape grown by `margin_m`: anything outside is surely `out`."""
        if self.shape == "circle":
            lats, lons, grow = [self.lat], [self.lon], self.radius_m + margin_m
        else:
            lats, lons, grow = [p[1] for p in self.ring], [p[0] for p in self.ring], margin_m
        dlat = grow / 111_000.0 * 1.01
        dlon = dlat / max(math.cos(math.radians(max(abs(x) for x in lats))), 0.01)
        return min(lats) - dlat, max(lats) + dlat, min(lons) - dlon, max(lons) + dlon

    def distance_m(self, lat: float, lon: float) -> float:
        """Metres to the edge: negative inside, positive outside."""
        if self.shape == "circle":
            return haversine_m(self.lat, self.lon, lat, lon) - self.radius_m
        return polygon_signed_distance_m([list(p) for p in self.ring], lat, lon)


def load_sites(geojson: dict[str, Any]) -> list[Site]:
    """Sites from `config/geofences.geojson`: a Point with `radius_m` is a circle, a Polygon is used as drawn."""
    sites = []
    for feat in geojson["features"]:
        props, geom = feat["properties"], feat["geometry"]
        if geom["type"] == "Point":
            lon, lat = geom["coordinates"][:2]
            sites.append(Site(props["id"], props["class"], "circle", float(lat), float(lon),
                              radius_m=float(props["radius_m"])))
        elif geom["type"] == "Polygon":
            ring = tuple((float(p[0]), float(p[1])) for p in geom["coordinates"][0])
            sites.append(Site(props["id"], props["class"], "polygon", ring[0][1], ring[0][0], ring=ring))
        else:
            raise ValueError(f"site {props.get('id')}: unsupported geometry {geom['type']}")
    return sites


class GeofenceEngine(Timeline):
    """ENTER / EXIT per site: `add(rec, now)`, `finalize(dev, watermark, hold, now)`, `shift(...)`, `flush(now)`."""

    kind = "event"

    def __init__(self, cfg: dict[str, Any], sites: list[Site], pipeline: str, event_time: bool = True):
        super().__init__(cfg, pipeline, event_time)
        self.sites = sites
        self.need = {IN: int(cfg["geofence_enter_records"]), OUT: int(cfg["geofence_exit_records"])}
        self.buffer_m = float(cfg["geofence_buffer_m"])
        self.boxes = [site.box(self.buffer_m + 1.0) for site in sites]

    def _blank(self) -> _State:
        return tuple((False, 0, 0) for _ in self.sites)

    def _prepare(self, rec: dict[str, Any]) -> tuple[int, ...]:
        return self.vote(rec["lat"], rec["lon"])

    def vote(self, lat: float, lon: float) -> tuple[int, ...]:
        out = []
        for site, (la0, la1, lo0, lo1) in zip(self.sites, self.boxes):
            if not (la0 <= lat <= la1 and lo0 <= lon <= lo1):
                out.append(OUT)
                continue
            d = site.distance_m(lat, lon)
            out.append(IN if d <= 0 else OUT if d > self.buffer_m else NONE)
        return tuple(out)

    def _step(self, state: _State, votes: tuple[int, ...], ts: int) -> tuple[_State, list[Fired]]:
        """One point through every site's state machine -> new state, fired ENTER / EXIT decisions."""
        new, fired = [], []
        for i, ((inside, run, start), v) in enumerate(zip(state, votes)):
            want = OUT if inside else IN
            if v == want:
                run, start = run + 1, start if run else ts
                if run >= self.need[want]:
                    kind = "ENTER" if want == IN else "EXIT"
                    fired.append((f"{self.sites[i].id}:{kind}:{start}", start, start, {"site": i, "type": kind}))
                    inside, run = not inside, 0
            elif v != NONE:
                run = 0
            new.append((inside, run, start))
        return tuple(new), fired

    def _payload(self, ev: Decision) -> dict[str, Any]:
        site = self.sites[ev.data["site"]]
        return {"site_id": site.id, "site_class": site.cls, "type": ev.data["type"], "ts_event": ev.ts_event,
                "ts_confirm": ev.confirm[0]}
