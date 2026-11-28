"""Trip engine by event time (PRD 4.5, ADR 0005): trip start, end and distance, provisional -> final, or retracted.

A trip starts at the first point of a run above `trip_start_kmh` that lasts `trip_start_s`, and ends at the first point of a
stop (at or below `trip_start_kmh`) that lasts `trip_end_s`. Distance is the haversine sum over the trip's points from start
to end; jump points (`quality=jump`) are never used. Speed is the record's `speed_kmh`, or the implied speed from the
previous point when the record has none.

The summary is decided when the stop has lasted `trip_end_s` and becomes final once the watermark is `finality_s` past that
point. Late points re-run the machine (shared `Timeline`): a trip whose start, end or distance moved is retracted and
issued again. A trip still running at the end of input is not reported.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from kalis.geo import haversine_m
from kalis.timeline import Decision, Fired, Timeline


class _Trip(NamedTuple):
    moving: bool  # inside a trip
    run_start: int | None  # first point of the current fast run (before the trip starts)
    trip_start: int
    dist_m: float
    last: tuple[int, float, float] | None  # (ts, lat, lon) of the previous point
    stop_start: int | None  # first point of the current stop (inside a trip)
    stop_dist_m: float  # distance when the stop began


_IDLE = _Trip(False, None, 0, 0.0, None, None, 0.0)


class TripEngine(Timeline):
    kind = "trip"

    def __init__(self, cfg: dict[str, Any], pipeline: str, event_time: bool = True):
        super().__init__(cfg, pipeline, event_time)
        self.start_kmh = float(cfg["trip_start_kmh"])
        self.start_ms = int(cfg["trip_start_s"] * 1000)
        self.end_ms = int(cfg["trip_end_s"] * 1000)

    def _blank(self) -> _Trip:
        return _IDLE

    def _prepare(self, rec: dict[str, Any]) -> tuple[float, float, float | None]:
        speed = rec.get("speed_kmh")
        return float(rec["lat"]), float(rec["lon"]), None if speed is None else float(speed)

    def _step(self, st: _Trip, item: tuple[float, float, float | None], ts: int) -> tuple[_Trip, list[Fired]]:
        lat, lon, speed = item
        step_m = 0.0 if st.last is None else haversine_m(st.last[1], st.last[2], lat, lon)
        if speed is None:
            speed = 0.0 if st.last is None else step_m / max((ts - st.last[0]) / 1000.0, 1.0) * 3.6
        here = (ts, lat, lon)
        fast = speed > self.start_kmh
        if not st.moving:
            if not fast:
                return _IDLE._replace(last=here), []
            run_start = ts if st.run_start is None else st.run_start
            dist = st.dist_m + step_m if st.run_start is not None else 0.0
            started = ts - run_start >= self.start_ms
            return _Trip(started, run_start, run_start, dist, here, None, 0.0), []
        dist = st.dist_m + step_m
        if fast:
            return st._replace(dist_m=dist, last=here, stop_start=None), []
        stop_start = ts if st.stop_start is None else st.stop_start
        stop_dist = dist if st.stop_start is None else st.stop_dist_m
        if ts - stop_start < self.end_ms:
            return st._replace(dist_m=dist, last=here, stop_start=stop_start, stop_dist_m=stop_dist), []
        start, end, metres = st.trip_start, stop_start, round(stop_dist, 1)
        fired = (f"trip:{start}:{end}:{int(metres)}", start, ts, {"ts_end": end, "distance_m": metres})
        return _IDLE._replace(last=here), [fired]

    def _payload(self, ev: Decision) -> dict[str, Any]:
        d = ev.data
        return {"ts_start": ev.ts_event, "ts_end": d["ts_end"], "duration_s": round((d["ts_end"] - ev.ts_event) / 1000.0, 1),
                "distance_m": d["distance_m"], "ts_confirm": ev.confirm[0]}
