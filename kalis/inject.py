"""Disturbance injector (MODE=inject, PRD 4.3): turn a clean GPS stream into the stream a real fleet sends.

Input: clean records in event-time order (canonical, or kit messages mapped by `config/kit-map.json`).
Output: envelopes (PRD 4.8)
  - `kind=truth`  the clean record, at once, in event-time order (ground truth for the measurer);
  - `kind=record` the disturbed record, in simulated arrival order (`ts_emit` = arrival ms);
  - `kind=label`  what was done to that record, next to it (for the measurer only; the corrector never reads it).

Every value comes from `config/scenario.json`. Randomness is per seed and per device, so the result does not depend on
how devices interleave, and the same seed gives the same output byte for byte.
"""

from __future__ import annotations

import heapq
import math
import random
from collections import deque
from collections.abc import Iterable, Iterator
from typing import Any

from kalis.geo import destination, haversine_m
from kalis.schema import envelope


def pick_dead_zones(seed: int, scenario: dict[str, Any], routes: list[dict[str, Any]]) -> list[dict[str, float]]:
    """Circles centred on points of distinct routes, chosen by seed (the scenario says how many and how big)."""
    dz = scenario["dead_zones"]
    rng = random.Random(f"kalis-deadzones:{seed}")
    chosen = rng.sample(range(len(routes)), k=min(dz["count"], len(routes)))
    zones = []
    for idx in chosen:
        coords = routes[idx]["geometry"]["coordinates"]
        lon, lat = coords[rng.randrange(len(coords))]
        zones.append({"lat": lat, "lon": lon, "radius_m": round(rng.uniform(*dz["radius_m"]), 1),
                      "route": routes[idx]["properties"]["id"]})
    return zones


class _Device:
    """Per-device disturbance state, with its own random stream."""

    def __init__(self, seed: int, device: str, first_ts: int, scenario: dict[str, Any]):
        self.rng = random.Random(f"kalis-inject:{seed}:{device}")
        self.later = random.Random(f"kalis-inject-later:{seed}:{device}")  # outages past the scenario length (ADR 0018)
        self.first_ts = first_ts
        self.held: list[tuple[dict[str, Any], int, list[str]]] = []
        self.jump_left = 0
        self.jump_offset = (0.0, 0.0)
        self.outages: deque[tuple[int, int]] = deque()
        self.next_outage_s = 0.0
        self._outage_windows(scenario)

    def _outage_windows(self, sc: dict[str, Any]) -> None:
        """Poisson-timed outages over the scenario length, each `outage_s` long."""
        rate_per_s = sc["random_outage_per_hour"] / 3600.0
        horizon = sc["minutes"] * 60.0
        self.rate_per_s, self.outage_s = rate_per_s, sc["outage_s"]
        t = 0.0
        while rate_per_s > 0:
            t += self.rng.expovariate(rate_per_s)
            if t >= horizon:
                break
            length = self.rng.uniform(*sc["outage_s"])
            self.outages.append((self.first_ts + int(t * 1000), self.first_ts + int((t + length) * 1000)))
            t += length
        self.next_outage_s = t  # the first start past the horizon; drawn on demand by a live run that never ends
        self.scenario_outages = len(self.outages)  # how many fall inside the scenario length (rate check)

    def in_outage(self, ts: int) -> bool:
        """Is `ts` inside an outage? Called with each device's records in event-time order, so past windows are dropped."""
        while self.rate_per_s > 0 and self.first_ts + self.next_outage_s * 1000 <= ts:
            length = self.later.uniform(*self.outage_s)
            start = self.next_outage_s
            self.outages.append((self.first_ts + int(start * 1000), self.first_ts + int((start + length) * 1000)))
            self.next_outage_s = start + length + self.later.expovariate(self.rate_per_s)
        while self.outages and self.outages[0][1] <= ts:
            self.outages.popleft()
        return any(a <= ts < b for a, b in self.outages)


class Injector:
    """Streaming injector: `feed()` one clean record, get the envelopes that are due; `flush()` at the end."""

    def __init__(self, seed: int, scenario: dict[str, Any], dead_zones: list[dict[str, float]]):
        self.seed = seed
        self.sc = scenario
        self.zones = dead_zones
        self.devices: dict[str, _Device] = {}
        self.pending: list[tuple[int, int, dict[str, Any]]] = []
        self.counter = 0
        self.now = -math.inf

    def _schedule(self, arrival: int, env: dict[str, Any]) -> None:
        heapq.heappush(self.pending, (arrival, self.counter, env))
        self.counter += 1

    def _due(self, until: float) -> Iterator[dict[str, Any]]:
        while self.pending and self.pending[0][0] <= until:
            yield heapq.heappop(self.pending)[2]

    def _in_dead_zone(self, rec: dict[str, Any]) -> bool:
        return any(haversine_m(rec["lat"], rec["lon"], z["lat"], z["lon"]) <= z["radius_m"] for z in self.zones)

    def _disturb(self, dev: _Device, rec: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        """What the device reports: jumps move the position, skew and drift move the clock."""
        sc, rng = self.sc, dev.rng
        out, kinds = dict(rec), []
        if dev.jump_left == 0 and rng.random() < sc["jump_p"]:
            dev.jump_left = rng.randint(*sc["jump_len"])
            dev.jump_offset = (rng.uniform(0, 360), rng.uniform(*sc["jump_km"]) * 1000)
            kinds.append("jump_start")
        if dev.jump_left > 0:
            dev.jump_left -= 1
            lat, lon = destination(rec["lat"], rec["lon"], *dev.jump_offset)
            out["lat"], out["lon"] = round(lat, 6), round(lon, 6)
            kinds.append("jump")
        number = _vehicle_number(rec["device_id"])
        skew_s = sc["skew"].get(number, 0)
        drift_s = sc["drift_s_per_min"].get(number, 0) * (rec["ts_event"] - dev.first_ts) / 60000.0
        cap = float(sc["drift_max_s"])  # a live run lasts days; unbounded drift would leave the clock hours off
        drift_s = max(-cap, min(cap, drift_s))
        if skew_s:
            kinds.append("skew")
        if drift_s:
            kinds.append("drift")
        out["ts_event"] = rec["ts_event"] + int(round((skew_s + drift_s) * 1000))
        return out, kinds

    def _send(self, dev: _Device, rec: dict[str, Any], true_ts: int, kinds: list[str], arrival: int) -> None:
        dup = dev.rng.random() < self.sc["dup_p"]
        copies = [(arrival, kinds)]
        if dup:
            copies.append((arrival + int(dev.rng.uniform(*self.sc["dup_delay_s"]) * 1000), kinds + ["dup"]))
        for copy_no, (at, labels) in enumerate(copies):
            self._schedule(at, envelope("record", "truth", rec["device_id"], rec["ts_event"], at, rec))
            label = {"device_id": rec["device_id"], "seq": rec.get("seq"), "ts_true": true_ts, "copy": copy_no,
                     "arrival": at, "kinds": labels}
            self._schedule(at, envelope("label", "truth", rec["device_id"], true_ts, at, label))

    def _release(self, dev: _Device, t: int) -> None:
        """A held backlog comes out as one burst shortly after coverage returns, oldest or newest first."""
        if not dev.held:
            return
        arrival = t + int(dev.rng.uniform(*self.sc["release_delay_s"]) * 1000)
        oldest_first = dev.rng.random() < self.sc["burst_order"]["oldest_first"]
        burst = dev.held if oldest_first else list(reversed(dev.held))
        order = "burst_oldest_first" if oldest_first else "burst_newest_first"
        for rec, true_ts, kinds in burst:
            self._send(dev, rec, true_ts, kinds + [order], arrival)
        dev.held = []

    def feed(self, rec: dict[str, Any]) -> list[dict[str, Any]]:
        """Take one clean record (event-time order); return the envelopes that have arrived by its time."""
        t = rec["ts_event"]
        dev = self.devices.get(rec["device_id"])
        if dev is None:
            dev = self.devices[rec["device_id"]] = _Device(self.seed, rec["device_id"], t, self.sc)
        out = [envelope("truth", "truth", rec["device_id"], t, t, rec)]
        reported, kinds = self._disturb(dev, rec)
        cut = [k for k, on in (("dead_zone", self._in_dead_zone(rec)), ("outage", dev.in_outage(t))) if on]
        if cut:
            dev.held.append((reported, t, kinds + cut))
        else:
            self._release(dev, t)
            self._send(dev, reported, t, kinds, t + int(dev.rng.uniform(0, self.sc["jitter_s"]) * 1000))
        self.now = max(self.now, t)
        out.extend(self._due(self.now))
        return out

    def flush(self) -> list[dict[str, Any]]:
        """End of input: release every backlog and everything still in flight."""
        for dev in self.devices.values():
            self._release(dev, int(self.now))
        return list(self._due(math.inf))


def _vehicle_number(device_id: str) -> str:
    """'truck-03' -> '3', the key `scenario.json` uses for per-vehicle clock faults."""
    digits = "".join(ch for ch in device_id.rsplit("-", 1)[-1] if ch.isdigit())
    return str(int(digits)) if digits else device_id


def inject(records: Iterable[dict[str, Any]], seed: int, scenario: dict[str, Any],
           dead_zones: list[dict[str, float]]) -> Iterator[dict[str, Any]]:
    """Whole-stream helper used by tests and `tools/`: feed every record, then flush."""
    inj = Injector(seed, scenario, dead_zones)
    for rec in records:
        yield from inj.feed(rec)
    yield from inj.flush()
