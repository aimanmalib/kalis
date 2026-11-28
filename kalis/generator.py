"""Backup clean GPS stream (MODE=generator, PRD 4.3): trucks loop stored Bengaluru routes at 1 Hz.

Used only while the starter kit has no continuous GPS feed. Deterministic for a given seed: the same seed gives the
same records, byte for byte. Records are canonical (PRD 4.2) and come out in event-time order.
"""

from __future__ import annotations

import bisect
import itertools
import json
import random
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from kalis import config
from kalis.geo import bearing_deg, haversine_m


def load_routes(folder: Path | None = None) -> list[dict[str, Any]]:
    """Every stored route feature in `config/routes/`, sorted by id (`plan.json` is the fetch plan, not a route)."""
    folder = folder or config.config_dir() / "routes"
    feats = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.geojson"))]
    return sorted(feats, key=lambda f: f["properties"]["id"])


def start_ms(scenario: dict[str, Any]) -> int:
    stamp = scenario["generator"]["start_utc"].replace("Z", "+00:00")
    return int(datetime.fromisoformat(stamp).timestamp() * 1000)


def device_id(scenario: dict[str, Any], n: int) -> str:
    return scenario["generator"]["device_id_format"].format(n=n)


class Vehicle:
    """One truck on one looped route: a timetable of arrival and departure seconds for every route vertex."""

    def __init__(self, route: dict[str, Any], rng: random.Random, gen: dict[str, Any]):
        coords = route["geometry"]["coordinates"]
        props = route["properties"]
        stops = set(props["stop_index"][1:])  # vertex 0 is the same place as the last stop of the loop
        pace = rng.uniform(*gen["pace_factor"])
        self.lat = [c[1] for c in coords]
        self.lon = [c[0] for c in coords]
        self.arrive: list[float] = []
        self.depart: list[float] = []
        t = 0.0
        for i in range(len(coords)):
            self.arrive.append(t)
            if i in stops:
                t += rng.uniform(*gen["dwell_s"])
            self.depart.append(t)
            if i < len(coords) - 1:
                t += max(props["segment_s"][i] * pace, 0.05)
        self.cycle = t
        self.phase = rng.uniform(0, self.cycle)
        self.seg_m = [haversine_m(self.lat[i], self.lon[i], self.lat[i + 1], self.lon[i + 1])
                      for i in range(len(coords) - 1)]

    def _heading(self, seg: int) -> float:
        seg = min(max(seg, 0), len(self.seg_m) - 1)
        return bearing_deg(self.lat[seg], self.lon[seg], self.lat[seg + 1], self.lon[seg + 1])

    def at(self, elapsed_s: float) -> tuple[float, float, float, float, bool]:
        """(lat, lon, speed km/h, heading, ignition) after `elapsed_s` seconds of simulation."""
        tau = (self.phase + elapsed_s) % self.cycle
        i = bisect.bisect_right(self.arrive, tau) - 1
        if tau <= self.depart[i] or i >= len(self.seg_m):
            moving_at_vertex = self.depart[i] == self.arrive[i]
            return self.lat[i], self.lon[i], 0.0, self._heading(i - 1 if i else 0), moving_at_vertex
        span = self.arrive[i + 1] - self.depart[i]
        f = (tau - self.depart[i]) / span if span > 0 else 1.0
        lat = self.lat[i] + (self.lat[i + 1] - self.lat[i]) * f
        lon = self.lon[i] + (self.lon[i + 1] - self.lon[i]) * f
        speed = self.seg_m[i] / span * 3.6 if span > 0 else 0.0
        return lat, lon, speed, self._heading(i), True


def generate(seed: int, scenario: dict[str, Any] | None = None,
             routes: list[dict[str, Any]] | None = None, endless: bool = False) -> Iterator[dict[str, Any]]:
    """Clean canonical records for every vehicle, in event-time order (ties by device id).

    Offline runs stop after the scenario's `minutes`. `endless=True` (the live run, ADR 0018) keeps going: positions are
    periodic in each vehicle's loop, so the first `minutes` are the same records and the stream simply never ends.
    """
    sc = scenario or config.load_json("scenario.json")
    routes = routes or load_routes()
    gen = sc["generator"]
    rng = random.Random(f"kalis-generator:{seed}")
    fleet = []
    for n in range(1, sc["vehicles"] + 1):
        route = routes[(n - 1) % len(routes)]
        fleet.append((device_id(sc, n), Vehicle(route, random.Random(f"{seed}:{n}:{rng.random()}"), gen)))
    fleet.sort(key=lambda item: item[0])
    t0 = start_ms(sc)
    step_ms = int(round(1000 / sc["hz"]))
    ticks = itertools.count() if endless else range(int(sc["minutes"] * 60 * sc["hz"]))
    for tick in ticks:
        ts = t0 + tick * step_ms
        for dev, veh in fleet:
            lat, lon, speed, heading, ignition = veh.at(tick * step_ms / 1000)
            yield {"device_id": dev, "ts_event": ts, "lat": round(lat, 6), "lon": round(lon, 6),
                   "speed_kmh": round(speed, 1), "heading": round(heading), "seq": tick, "ignition": ignition}
