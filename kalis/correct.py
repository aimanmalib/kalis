"""Kalis corrector (MODE=correct, PRD 4.4): repair a disturbed GPS stream per device, by event time.

Input: envelopes from the disturbed topic. Only `kind=record` is read; every other kind (including `truth` and `label`)
is dropped before its payload is touched, so ground truth can never leak into the corrected stream (PRD 4.4, ADR 0003).

Per device:
  - duplicates are dropped (LRU of `dedupe_lru` keys, expiring `dedupe_ttl_s` behind the device's newest event time);
  - records wait in a min-heap until the device watermark (newest event time minus `allowed_lateness_s`) passes them, then
    leave in event-time order (`order=in_order`);
  - a record older than what already left, but within `history_min`, is emitted at once as `order=late` (a correction);
    older still is `too_late`: counted in health, not used;
  - GPS jumps (implied speed above `max_speed_kmh` that comes back within `jump_max_records`) get `quality=jump`;
  - a device that was moving and has sent nothing for `silence_s` is `silent` since its last event time.
  - a device whose clock runs far from the fleet's gets its event times corrected (`kalis.skew`); when the applied
    correction changes, the device's buffered state is re-timed with it, and its records carry `skew_s` so the engines
    downstream can re-time theirs (ADR 0005).
Every `health_every_s` of processing time, one `health` envelope per device.

Processing time is the `ts_emit` of the incoming envelope (its arrival), so offline replays behave like live runs.
"""

from __future__ import annotations

import bisect
import heapq
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from kalis.adapter import adapt
from kalis.geo import haversine_m
from kalis.schema import envelope
from kalis.skew import SkewEstimator

PIPELINE = "kalis"


@dataclass
class _Device:
    device_id: str
    max_seen: int = -1
    last_released: int | None = None
    last_arrival: int = 0
    last_speed: float = 0.0
    heap: list[tuple[int, int, dict[str, Any]]] = field(default_factory=list)
    anchor: dict[str, Any] | None = None
    pending: list[dict[str, Any]] = field(default_factory=list)
    history: list[tuple[int, float, float]] = field(default_factory=list)
    silent_since: int | None = None
    skew_ms: int = 0
    counts: dict[str, int] = field(default_factory=lambda: dict.fromkeys(
        ("received", "duplicates", "late", "jumps", "too_late", "emitted"), 0))


def _speed_kmh(a: tuple[int, float, float], b: tuple[int, float, float]) -> float:
    """Implied speed between two (ts_ms, lat, lon) points; time gaps under one second count as one second."""
    dt_s = max(abs(b[0] - a[0]) / 1000.0, 1.0)
    return haversine_m(a[1], a[2], b[1], b[2]) / dt_s * 3.6


def _point(rec: dict[str, Any]) -> tuple[int, float, float]:
    return rec["ts_event"], rec["lat"], rec["lon"]


class Corrector:
    """Streaming corrector: `feed()` one input envelope, get the envelopes it causes; `flush()` at end of input."""

    def __init__(self, cfg: dict[str, Any], canonical: dict[str, Any]):
        self.lateness_ms = int(cfg["allowed_lateness_s"] * 1000)
        self.history_ms = int(cfg["history_min"] * 60_000)
        self.silence_ms = int(cfg["silence_s"] * 1000)
        self.silence_min_kmh = float(cfg["silence_min_kmh"])
        self.max_kmh = float(cfg["max_speed_kmh"])
        self.jump_max = int(cfg["jump_max_records"])
        self.lru_size = int(cfg["dedupe_lru"])
        self.dedupe_ttl_ms = int(cfg["dedupe_ttl_s"] * 1000)
        self.health_ms = int(cfg["health_every_s"] * 1000)
        self.canonical = canonical
        self.skew = SkewEstimator(cfg)
        self.devices: dict[str, _Device] = {}
        self.seen: OrderedDict[tuple[str, int, float, float], int] = OrderedDict()
        self.clock: int | None = None
        self.next_health = 0
        self.next_idle_check = 0
        self.tiebreak = 0
        self.quarantined = 0

    # ---- public state used by the geofence and trip engines (plan P1c, P1d) ----

    def watermark(self, device_id: str) -> int | None:
        dev = self.devices.get(device_id)
        return None if dev is None or dev.max_seen < 0 else dev.max_seen - self.lateness_ms

    def silent_since(self, device_id: str) -> int | None:
        dev = self.devices.get(device_id)
        return None if dev is None else dev.silent_since

    # ---- input ----

    def feed(self, env: Any) -> list[dict[str, Any]]:
        if not isinstance(env, dict) or env.get("kind") != "record":
            return []  # truth, label and anything else: dropped unread
        arrival = env.get("ts_emit")
        if not isinstance(arrival, int) or isinstance(arrival, bool):
            arrival = self.clock if self.clock is not None else int(time.time() * 1000)
        out = self._advance(arrival)
        got = adapt(env.get("payload"), self.canonical)
        if not got.ok:
            self.quarantined += 1
            out.append(envelope("quarantine", PIPELINE, env.get("device_id") if isinstance(env.get("device_id"), str)
                                else None, None, self._now(), {"reason": got.reason}))
            return out
        rec = dict(got.record)
        rec["ts_ingest"] = arrival
        dev = self.devices.get(rec["device_id"])
        if dev is None:
            dev = self.devices[rec["device_id"]] = _Device(rec["device_id"])
        dev.counts["received"] += 1
        dev.last_arrival = arrival
        dev.last_speed = float(rec.get("speed_kmh") or 0.0)
        dev.silent_since = None
        if self._is_duplicate(dev, rec):
            dev.counts["duplicates"] += 1
            return out
        rec["ts_raw"] = rec["ts_event"]
        self.skew.observe(dev.device_id, arrival, rec["ts_raw"])
        target = self.skew.target(dev.device_id, dev.skew_ms)
        if target != dev.skew_ms:
            self._retime(dev, target)
        _apply_skew(rec, dev.skew_ms)
        ts = rec["ts_event"]
        dev.max_seen = max(dev.max_seen, ts)
        if dev.last_released is None or ts > dev.last_released:
            self.tiebreak += 1
            heapq.heappush(dev.heap, (ts, self.tiebreak, rec))
        elif ts >= dev.max_seen - self.history_ms:
            out.append(self._late(dev, rec))
        else:
            dev.counts["too_late"] += 1
        out.extend(self._release(dev, dev.max_seen - self.lateness_ms))
        return out

    def flush(self) -> list[dict[str, Any]]:
        """End of input: release every buffered record (unconfirmed jump candidates count as ok), then a last health."""
        out: list[dict[str, Any]] = []
        for dev in self.devices.values():
            out.extend(self._release(dev, dev.max_seen))
            for rec in dev.pending:
                out.append(self._emit(dev, rec, "ok", "in_order"))
                dev.anchor = rec
            dev.pending = []
        out.extend(self._health_all())
        return out

    # ---- internals ----

    def _now(self) -> int:
        return self.clock if self.clock is not None else 0

    def _is_duplicate(self, dev: _Device, rec: dict[str, Any]) -> bool:
        key = (dev.device_id, rec["ts_event"], round(rec["lat"], 6), round(rec["lon"], 6))
        if key in self.seen and rec["ts_event"] >= dev.max_seen - self.dedupe_ttl_ms:
            self.seen.move_to_end(key)
            return True
        self.seen[key] = rec["ts_event"]
        self.seen.move_to_end(key)
        while len(self.seen) > self.lru_size:
            self.seen.popitem(last=False)
        return False

    def _advance(self, arrival: int) -> list[dict[str, Any]]:
        """Move the processing clock: release idle devices, mark silence, emit health when due."""
        out: list[dict[str, Any]] = []
        if self.clock is None:
            self.clock = arrival
            self.next_health = arrival + self.health_ms
            self.next_idle_check = arrival
        self.clock = max(self.clock, arrival)
        if self.clock >= self.next_idle_check:
            self.next_idle_check = self.clock + 1000
            for dev in self.devices.values():
                idle = self.clock - dev.last_arrival
                if dev.heap and idle > self.lateness_ms:
                    out.extend(self._release(dev, dev.max_seen))
                if dev.silent_since is None and idle > self.silence_ms and dev.last_speed > self.silence_min_kmh:
                    dev.silent_since = dev.max_seen
        if self.clock >= self.next_health:
            out.extend(self._health_all())
            missed = (self.clock - self.next_health) // self.health_ms + 1
            self.next_health += missed * self.health_ms
        return out

    def _retime(self, dev: _Device, skew_ms: int) -> None:
        """The applied clock correction changed: move the device's buffered records and time marks with it."""
        d = dev.skew_ms - skew_ms
        dev.skew_ms = skew_ms
        if dev.max_seen >= 0:
            dev.max_seen += d
        if dev.last_released is not None:
            dev.last_released += d
        for _, _, rec in dev.heap:
            _apply_skew(rec, skew_ms)
        dev.heap = [(rec["ts_event"], tb, rec) for _, tb, rec in dev.heap]
        heapq.heapify(dev.heap)
        dev.history = [(ts + d, lat, lon) for ts, lat, lon in dev.history]
        if dev.anchor is not None:
            dev.anchor = {**dev.anchor, "ts_event": dev.anchor["ts_event"] + d}
        for rec in dev.pending:
            _apply_skew(rec, skew_ms)

    def _release(self, dev: _Device, upto: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        while dev.heap and dev.heap[0][0] <= upto:
            ts, _, rec = heapq.heappop(dev.heap)
            dev.last_released = ts
            out.extend(self._jump_filter(dev, rec))
        cut = bisect.bisect_left(dev.history, (dev.max_seen - self.history_ms,))
        if cut:
            del dev.history[:cut]
        return out

    def _jump_filter(self, dev: _Device, rec: dict[str, Any]) -> list[dict[str, Any]]:
        """In-order records: hold up to `jump_max_records` implausible points until the track comes back or moves on."""
        if dev.anchor is None or _speed_kmh(_point(dev.anchor), _point(rec)) <= self.max_kmh:
            out = [self._emit(dev, p, "jump", "in_order") for p in dev.pending]
            dev.pending = []
            out.append(self._emit(dev, rec, "ok", "in_order"))
            dev.anchor = rec
            return out
        dev.pending.append(rec)
        if len(dev.pending) <= self.jump_max:
            return []
        out = [self._emit(dev, p, "ok", "in_order") for p in dev.pending]  # the track moved on: a real relocation
        dev.anchor, dev.pending = dev.pending[-1], []
        return out

    def _late(self, dev: _Device, rec: dict[str, Any]) -> dict[str, Any]:
        """A record older than what already left: judge it against its event-time neighbours, emit it as a correction."""
        dev.counts["late"] += 1
        pt = _point(rec)
        i = bisect.bisect_left(dev.history, pt)
        before = dev.history[i - 1] if i > 0 else None
        after = dev.history[i] if i < len(dev.history) else None
        too_fast = [_speed_kmh(n, pt) > self.max_kmh for n in (before, after) if n is not None]
        quality = "jump" if too_fast and all(too_fast) else "ok"
        return self._emit(dev, rec, quality, "late")

    def _emit(self, dev: _Device, rec: dict[str, Any], quality: str, order: str) -> dict[str, Any]:
        dev.counts["emitted"] += 1
        if quality == "jump":
            dev.counts["jumps"] += 1
        else:
            bisect.insort(dev.history, _point(rec))
        return envelope("record", PIPELINE, dev.device_id, rec["ts_event"], self._now(),
                        {**rec, "quality": quality, "order": order})

    def _health_all(self) -> list[dict[str, Any]]:
        return [self._health(dev) for dev in self.devices.values()]

    def _health(self, dev: _Device) -> dict[str, Any]:
        c = dev.counts
        received = max(c["received"], 1)
        silent_for = None if dev.silent_since is None else round((self._now() - dev.last_arrival) / 1000.0, 1)
        payload = {**c, "pct_late": round(100.0 * c["late"] / received, 2),
                   "pct_duplicates": round(100.0 * c["duplicates"] / received, 2),
                   "pct_jumps": round(100.0 * c["jumps"] / received, 2),
                   "skew_s": round(dev.skew_ms / 1000.0, 1), "skew_estimate_s": _seconds(self.skew.estimate(dev.device_id)), "silent": dev.silent_since is not None, "silent_since": dev.silent_since,
                   "silent_for_s": silent_for, "watermark": self.watermark(dev.device_id), "buffered": len(dev.heap)}
        return envelope("health", PIPELINE, dev.device_id, dev.max_seen if dev.max_seen >= 0 else None,
                        self._now(), payload)


def _apply_skew(rec: dict[str, Any], skew_ms: int) -> None:
    """Event time = raw device time minus the applied correction; flagged when a correction is applied."""
    rec["ts_event"] = rec["ts_raw"] - skew_ms
    rec["skew_s"] = round(skew_ms / 1000.0, 1)
    rec["skew_corrected"] = bool(skew_ms)


def _seconds(ms: float | None) -> float | None:
    return None if ms is None else round(ms / 1000.0, 1)
