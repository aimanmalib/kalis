"""Geofence engine by event time (PRD 4.5): ENTER / EXIT, provisional -> final, or retracted when late data changes them.

Input: canonical records (the corrector's `record` payloads, or raw records for the naive pipeline). Records with
`quality=jump` are never used.

Each point gets one vote per site: `in` (inside the shape), `out` (further than `geofence_buffer_m` beyond its edge) or no
vote (inside the buffer ring, so a truck parked on the fence does not flap). A site flips after `geofence_enter_records`
`in` votes in a row (ENTER) or `geofence_exit_records` `out` votes in a row (EXIT); the event time is the first point of
that run. ADR 0004.

Event-time mode (Kalis): points are kept per device in event-time order for `history_min`, with the site state after each
point. A late point is inserted where it belongs and the state machine is re-run from there; events that no longer come
out are retracted, new ones come out provisional. `finalize()` turns a provisional event final once the device watermark
is `finality_s` past it and the device is not silent; `flush()` (end of input) finalizes the rest.

Arrival mode (naive, `event_time=False`): points are taken in the order they arrive, decisions are final at once and
nothing is ever retracted. Same votes, same thresholds, same code path for the state machine.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field
from typing import Any

from kalis.geo import haversine_m, polygon_signed_distance_m
from kalis.schema import envelope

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


@dataclass
class _Event:
    id: str
    site: int
    type: str
    ts_event: int
    confirm: tuple[int, int]  # key of the point that confirmed it
    status: str = "pending"  # pending (not yet published) | provisional | final


@dataclass
class _Track:
    keys: list[tuple[int, int]] = field(default_factory=list)  # (ts_event, arrival counter), sorted
    votes: list[tuple[int, ...]] = field(default_factory=list)
    states: list[_State] = field(default_factory=list)  # state after each point
    base: _State = ()  # state before keys[0]
    events: list[_Event] = field(default_factory=list)  # current decisions, by confirm key
    published: dict[str, _Event] = field(default_factory=dict)  # what consumers were told, by id
    max_ts: int = -1


class GeofenceEngine:
    """`add(rec, now)` one record -> event envelopes; `finalize(dev, watermark, silent, now)`; `flush(now)`."""

    def __init__(self, cfg: dict[str, Any], sites: list[Site], pipeline: str, event_time: bool = True):
        self.sites = sites
        self.pipeline = pipeline
        self.event_time = event_time
        self.need = {IN: int(cfg["geofence_enter_records"]), OUT: int(cfg["geofence_exit_records"])}
        self.buffer_m = float(cfg["geofence_buffer_m"])
        self.boxes = [site.box(self.buffer_m + 1.0) for site in sites]
        self.finality_ms = int(cfg["finality_s"] * 1000)
        self.history_ms = int(cfg["history_min"] * 60_000)
        self.tracks: dict[str, _Track] = {}
        self.counter = 0
        self.counts = dict.fromkeys(("provisional", "final", "retract", "retract_after_final"), 0)

    def _blank(self) -> _State:
        return tuple((False, 0, 0) for _ in self.sites)

    def vote(self, lat: float, lon: float) -> tuple[int, ...]:
        out = []
        for site, (la0, la1, lo0, lo1) in zip(self.sites, self.boxes):
            if not (la0 <= lat <= la1 and lo0 <= lon <= lo1):
                out.append(OUT)
                continue
            d = site.distance_m(lat, lon)
            out.append(IN if d <= 0 else OUT if d > self.buffer_m else NONE)
        return tuple(out)

    def _step(self, state: _State, votes: tuple[int, ...], ts: int) -> tuple[_State, list[tuple[int, str, int]]]:
        """One point through every site's state machine -> new state, [(site index, type, event ts)]."""
        new, fired = [], []
        for i, ((inside, run, start), v) in enumerate(zip(state, votes)):
            want = OUT if inside else IN
            if v == want:
                run, start = run + 1, start if run else ts
                if run >= self.need[want]:
                    fired.append((i, "ENTER" if want == IN else "EXIT", start))
                    inside, run = not inside, 0
            elif v != NONE:
                run = 0
            new.append((inside, run, start))
        return tuple(new), fired

    def _env(self, dev: str, ev: _Event, status: str, now: int) -> dict[str, Any]:
        site = self.sites[ev.site]
        self.counts[status] += 1
        return envelope("event", self.pipeline, dev, ev.ts_event, now,
                        {"id": ev.id, "site_id": site.id, "site_class": site.cls, "type": ev.type,
                         "status": status, "ts_event": ev.ts_event, "ts_confirm": ev.confirm[0]})

    def _event(self, dev: str, site: int, kind: str, ts: int, confirm: tuple[int, int]) -> _Event:
        return _Event(f"{dev}:{self.sites[site].id}:{kind}:{ts}", site, kind, ts, confirm)

    # ---- input ----

    def add(self, rec: dict[str, Any], now: int, publish: bool = True) -> list[dict[str, Any]]:
        """Place one record. With `publish=False` the decisions change but nothing is announced until `publish()`."""
        if rec.get("quality") == "jump":
            return []
        dev, ts = rec["device_id"], int(rec["ts_event"])
        tr = self.tracks.get(dev)
        if tr is None:
            tr = self.tracks[dev] = _Track(base=self._blank())
        self.counter += 1
        key = (ts, self.counter)
        votes = self.vote(rec["lat"], rec["lon"])
        if not self.event_time:
            return self._add_arrival(dev, tr, key, votes, now)
        if tr.max_ts >= 0 and ts < tr.max_ts - self.history_ms:
            return []  # older than the history kept: cannot be placed
        i = bisect.bisect(tr.keys, key)
        tr.keys.insert(i, key)
        tr.votes.insert(i, votes)
        tr.states.insert(i, tr.base)
        tr.max_ts = max(tr.max_ts, ts)
        self._rerun(dev, tr, i)
        self._trim(tr)
        return self.publish(dev, now) if publish else []

    def _add_arrival(self, dev: str, tr: _Track, key: tuple[int, int], votes: tuple[int, ...],
                     now: int) -> list[dict[str, Any]]:
        state, fired = self._step(tr.base, votes, key[0])
        tr.base = state
        tr.max_ts = max(tr.max_ts, key[0])
        return [self._env(dev, self._event(dev, s, kind, ts, key), "final", now) for s, kind, ts in fired]

    def _rerun(self, dev: str, tr: _Track, i: int) -> None:
        """Re-run the state machine from point i; decisions confirmed before it stand, the rest are replaced."""
        state = tr.states[i - 1] if i else tr.base
        start = tr.keys[i]
        events = [e for e in tr.events if e.confirm < start]
        known = {e.id: e for e in tr.events if e.confirm >= start}
        for j in range(i, len(tr.keys)):
            state, fired = self._step(state, tr.votes[j], tr.keys[j][0])
            tr.states[j] = state
            for s, kind, ts in fired:
                ev = self._event(dev, s, kind, ts, tr.keys[j])
                prev = known.get(ev.id) or tr.published.get(ev.id)
                if prev is not None:
                    prev.confirm = ev.confirm
                    ev = prev
                events.append(ev)
        tr.events = events

    def publish(self, dev: str, now: int) -> list[dict[str, Any]]:
        """Tell consumers what changed since the last publish: retract what is gone, announce what is new."""
        tr = self.tracks.get(dev)
        if tr is None or not self.event_time:
            return []
        current = {e.id for e in tr.events}
        out = []
        for gone in sorted((e for i, e in tr.published.items() if i not in current), key=lambda e: e.confirm):
            if gone.status == "final":
                self.counts["retract_after_final"] += 1
            out.append(self._env(dev, gone, "retract", now))
            gone.status = "pending"
            del tr.published[gone.id]
        for ev in tr.events:
            if ev.id not in tr.published:
                ev.status = "provisional"
                tr.published[ev.id] = ev
                out.append(self._env(dev, ev, "provisional", now))
        return out

    def _trim(self, tr: _Track) -> None:
        cut = bisect.bisect_left(tr.keys, (tr.max_ts - self.history_ms, -1))
        if cut:
            tr.base = tr.states[cut - 1]
            del tr.keys[:cut], tr.votes[:cut], tr.states[:cut]
            floor = tr.keys[0] if tr.keys else (tr.max_ts, math.inf)
            done = [e for e in tr.events if e.status == "final" and e.confirm < floor]
            for ev in done:
                tr.published.pop(ev.id, None)
            tr.events = [e for e in tr.events if not (e.status == "final" and e.confirm < floor)]

    # ---- finality ----

    def finalize(self, dev: str, watermark: int | None, hold: bool, now: int) -> list[dict[str, Any]]:
        """Publish, then make final the events of `dev` the watermark passed by `finality_s`.

        `hold` (the device is silent, or late records are still arriving) defers both: no decision is announced or
        made final while the picture can still change.
        """
        tr = self.tracks.get(dev)
        if tr is None or watermark is None or hold or not self.event_time:
            return []
        out = self.publish(dev, now)
        for ev in tr.events:
            if ev.status == "provisional" and ev.ts_event + self.finality_ms <= watermark:
                ev.status = "final"
                out.append(self._env(dev, ev, "final", now))
        return out

    def flush(self, now: int) -> list[dict[str, Any]]:
        """End of input: nothing else can arrive, so every provisional event is final."""
        out = []
        for dev, tr in self.tracks.items():
            out.extend(self.publish(dev, now))
            for ev in tr.events:
                if ev.status == "provisional":
                    ev.status = "final"
                    out.append(self._env(dev, ev, "final", now))
        return out
