"""Live dashboard state: positions, feed, health and the live scoreboard, kept in memory with a JSON snapshot.

The measurer is the same code as `tools/measure.py` (PRD 4.7): reference = the geofence and trip engines run over the
`kind=truth` records as they arrive (in event order on the truth topic); outputs = the alerts and trips each pipeline
posted. Only what the scorer needs is kept (alerts, trips, silence labels, duplicate keys), so memory stays bounded:
every window is a capped deque and the duplicate keys are an LRU of `dup_keys_max` keys per pipeline (ADR 0019).
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict, deque
from pathlib import Path
from typing import Any

from kalis import measure
from kalis.geofence import GeofenceEngine, load_sites
from kalis.trips import TripEngine

PIPES = ("naive", "kalis")


def _now_ms() -> int:
    return int(time.time() * 1000)


class LiveState:
    def __init__(self, web: dict[str, Any], cfg: dict[str, Any], sites_geojson: dict[str, Any], clock=_now_ms):
        self.web, self.cfg, self.clock = web, cfg, clock
        self.sites = load_sites(sites_geojson)
        self.names = {f["properties"]["id"]: f["properties"]["name"] for f in sites_geojson["features"]}
        self.lock = threading.Lock()
        cap = int(web["window_max_envelopes"])
        self.ref_engines = (GeofenceEngine(cfg, self.sites, "truth", event_time=False),
                            TripEngine(cfg, "truth", event_time=False))
        self.ref: deque = deque(maxlen=cap)
        self.scored: dict[str, deque] = {p: deque(maxlen=cap) for p in PIPES}
        self.labels: deque = deque(maxlen=cap)
        self.dup_keys: dict[str, OrderedDict] = {p: OrderedDict() for p in PIPES}
        self.dup_keys_max = int(web["dup_keys_max"])
        self.dups = {p: 0 for p in PIPES}
        self.positions: dict[str, dict[str, dict[str, Any]]] = {s: {} for s in web["streams"]}
        self.trails: dict[str, dict[str, deque]] = {s: {} for s in web["streams"]}
        self.health: dict[str, dict[str, Any]] = {}
        self.feed: deque = deque(maxlen=int(web["feed_max"]))
        self.counts = {s: 0 for s in web["streams"]}
        self.last_post = {s: None for s in web["streams"]}
        self._metrics: dict[str, Any] | None = None
        self._metrics_at = 0
        self.version = 0

    # ingest -------------------------------------------------------------------------------------------------------

    def add(self, stream: str, envs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Store envelopes; return the small updates pushed to SSE listeners."""
        updates: list[dict[str, Any]] = []
        now = self.clock()
        with self.lock:
            self.counts[stream] += len(envs)
            self.last_post[stream] = now
            for env in envs:
                self._measure(stream, env)
                upd = self._apply(stream, env, now)
                if upd:
                    updates.append(upd)
            self.version += 1
        return updates

    def _measure(self, stream: str, env: dict[str, Any]) -> None:
        kind, p = env["kind"], env["payload"]
        if stream == "truth":
            if kind == "truth":
                for eng in self.ref_engines:
                    self.ref.extend(eng.add(p, int(env["ts_event"])))
            elif kind == "label" and p.get("copy", 0) == 0 and any(k in measure.SILENT_KINDS for k in p.get("kinds", ())):
                self.labels.append(p)
            return
        if kind in ("event", "trip"):
            self.scored[stream].append(env)
        elif kind == "record":
            key = (p.get("device_id"), p.get("seq"), p.get("ts_raw", p.get("ts_event")), p.get("lat"), p.get("lon"))
            seen = self.dup_keys[stream]
            if key in seen:
                self.dups[stream] += 1
                seen.move_to_end(key)
                return
            seen[key] = None
            if len(seen) > self.dup_keys_max:
                seen.popitem(last=False)

    def _apply(self, stream: str, env: dict[str, Any], now: int) -> dict[str, Any] | None:
        kind, dev, p = env["kind"], env.get("device_id"), env["payload"]
        if kind in ("record", "truth") and dev:
            pos = {"lat": p["lat"], "lon": p["lon"], "ts_event": env.get("ts_event"), "ts_emit": env["ts_emit"],
                   "arrived": now, "speed_kmh": p.get("speed_kmh")}
            prev = self.positions[stream].get(dev)
            if prev is None or (pos["ts_event"] or 0) >= (prev["ts_event"] or 0) or stream == "naive":
                self.positions[stream][dev] = pos
            trail = self.trails[stream].setdefault(dev, deque(maxlen=int(self.web["trail_max_points"])))
            trail.append([env.get("ts_event"), env["ts_emit"], p["lat"], p["lon"]])
            return {"t": "pos", "s": stream, "d": dev, **{k: pos[k] for k in ("lat", "lon", "ts_event", "speed_kmh")}}
        if kind == "health" and stream == "kalis" and dev:
            self.health[dev] = {**p, "ts_emit": env["ts_emit"]}
            return {"t": "health", "d": dev, "silent": p.get("silent"), "silent_since": p.get("silent_since")}
        if kind == "event":
            site = p.get("site_id")
            item = {"t": "event", "s": stream, "d": dev, "type": p.get("type"), "site": site,
                    "site_name": self.names.get(site, site), "status": p.get("status"),
                    "ts_event": env.get("ts_event"), "ts_emit": env["ts_emit"], "id": p.get("id")}
            self.feed.appendleft(item)
            return item
        return None

    # reads --------------------------------------------------------------------------------------------------------

    def devices(self) -> list[str]:
        with self.lock:
            return sorted({d for s in self.positions.values() for d in s} | set(self.health))

    def view(self) -> dict[str, Any]:
        """Everything the live page needs on first load."""
        now = self.clock()
        silent_ms = int(self.web["silent_after_s"] * 1000)
        with self.lock:
            vehicles = []
            for dev in sorted({d for s in self.positions.values() for d in s}):
                k = self.positions["kalis"].get(dev) or self.positions["truth"].get(dev)
                h = self.health.get(dev, {})
                silent = bool(h.get("silent")) or (k is not None and now - k["arrived"] > silent_ms)
                speed = (k or {}).get("speed_kmh") or 0
                state = "silent" if silent else ("moving" if speed >= self.web["moving_min_kmh"] else "stopped")
                vehicles.append({"d": dev, "state": state, "silent_since": h.get("silent_since"),
                                 **{s: self.positions[s].get(dev) for s in self.positions}})
            return {"vehicles": vehicles, "feed": list(self.feed), "counts": dict(self.counts),
                    "last_post": dict(self.last_post), "metrics": self._metrics}

    def device(self, dev: str) -> dict[str, Any] | None:
        with self.lock:
            if not any(dev in t for t in self.trails.values()) and dev not in self.health:
                return None
            return {"d": dev, "health": self.health.get(dev),
                    "trails": {s: list(self.trails[s].get(dev, [])) for s in self.trails}}

    def health_table(self) -> list[dict[str, Any]]:
        with self.lock:
            return [{"d": d, **h} for d, h in sorted(self.health.items())]

    def metrics(self, force: bool = False) -> dict[str, Any] | None:
        """Live scoreboard (same scorer as MEASURED.md), recomputed at most every `metrics_every_s`."""
        now = self.clock()
        if not force and self._metrics is not None and now - self._metrics_at < self.web["metrics_every_s"] * 1000:
            return self._metrics
        with self.lock:
            if not self.counts.get("truth"):
                return None
            ref, labels = list(self.ref), list(self.labels)
            outs, dups = {p: list(self.scored[p]) for p in PIPES}, dict(self.dups)
        result: dict[str, Any] = {}
        for p in PIPES:
            raw = measure.score(self.cfg, ref, outs[p], labels)
            raw["dup_leaked"] = dups[p]
            result[p] = measure.summarise([raw])
        result["truth_records"] = self.counts["truth"]
        self._metrics, self._metrics_at = result, now
        return result

    # snapshot -----------------------------------------------------------------------------------------------------

    def save(self, folder: Path) -> Path:
        """Write the window atomically; a restart reloads it (PRD 4.10)."""
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / self.web["snapshot_file"]
        with self.lock:
            data = {"v": 2, "saved": self.clock(), "ref": list(self.ref), "labels": list(self.labels),
                    "scored": {p: list(d) for p, d in self.scored.items()}, "dups": self.dups, "counts": self.counts,
                    "positions": self.positions, "health": self.health, "feed": list(self.feed),
                    "trails": {s: {d: list(t) for d, t in tr.items()} for s, tr in self.trails.items()}}
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
        return path

    def load(self, folder: Path) -> bool:
        path = folder / self.web["snapshot_file"]
        if not path.is_file():
            return False
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("v") != 2:
            return False
        cap = int(self.web["trail_max_points"])
        with self.lock:
            self.ref.extend(data["ref"])
            self.labels.extend(data["labels"])
            for p in PIPES:
                self.scored[p].extend(data["scored"].get(p, []))
                self.dups[p] = int(data["dups"].get(p, 0))
            for s in self.positions:
                self.positions[s].update(data["positions"].get(s, {}))
                for d, t in data["trails"].get(s, {}).items():
                    self.trails[s][d] = deque(t, maxlen=cap)
                self.counts[s] = int(data["counts"].get(s, 0))
            self.health.update(data["health"])
            self.feed.extend(data["feed"])
            self.version += 1
        return True
