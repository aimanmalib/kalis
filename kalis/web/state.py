"""Live dashboard state: positions, feed, health and the live scoreboard, kept in memory with a JSON snapshot.

The measurer is the same code as `tools/measure.py`: reference = the geofence and trip engines run over the
`kind=truth` records as they arrive (in event order on the truth topic); outputs = the alerts and trips each pipeline
posted. Only what the scorer needs is kept (alerts, trips, silence labels, duplicate keys), so memory stays bounded:
every window is a capped deque and the duplicate keys are an LRU of `dup_keys_max` keys per pipeline (ADR 0019).
The scoreboard is a rolling window in event time (`score_window_min`): a gap (a redeploy, a lost post) ages out on its
own, and a reference event younger than `final_horizon_s` is "awaiting", not "missed", for both pipelines (ADR 0020).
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


def _event_ms(env: dict[str, Any]) -> int:
    """Event time of a stored envelope or label: what the rolling window prunes by."""
    if "ts_true" in env:
        return int(env["ts_true"])
    p = env.get("payload", {})
    return int(env.get("ts_event") or p.get("ts_event") or p.get("ts_start") or 0)


def _median(xs: deque) -> float | None:
    s = sorted(xs)
    return None if not s else round(s[len(s) // 2] / 1000.0, 1)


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
        self.ref_warm_ms = 0  # set by load(): only a dashboard that resumes a run catches up (ADR 0034)
        self.ref_first: dict[str, int] = {}
        self.scored: dict[str, deque] = {p: deque(maxlen=cap) for p in PIPES}
        self.labels: deque = deque(maxlen=cap)
        self.window_ms = int(web["score_window_min"] * 60_000)
        self.horizon_ms = int(web["final_horizon_s"] * 1000)
        self.event_now: int | None = None
        self.holds: dict[str, deque] = {p: deque(maxlen=int(web["lag_samples"])) for p in PIPES}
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
                if env["kind"] == "record" and stream in self.holds and env["payload"].get("ts_ingest") is not None:
                    held = int(env["ts_emit"]) - int(env["payload"]["ts_ingest"])
                    if held > 0:  # released at arrival (a post-outage burst) = not held; it would drag the median to 0
                        self.holds[stream].append(held)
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
                ts = int(env["ts_event"])
                dev = p.get("device_id") or env.get("device_id")
                # After a restart the reference engines start empty while the pipelines keep running. An ENTER for a truck
                # already parked in a site, or a trip already under way, then starts at the truck's first record in this
                # process: those are dropped so a restart does not invent missed alerts (ADR 0034). A fresh state (the
                # start of a run) keeps the engines' normal behaviour: ref_warm_ms is set only when load() resumes a run.
                first = self.ref_first.setdefault(dev, ts) if dev is not None else None
                for eng in self.ref_engines:
                    for out in eng.add(p, ts):
                        if self.ref_warm_ms and first is not None and _event_ms(out) <= first + self.ref_warm_ms:
                            continue
                        self.ref.append(out)
                if self.event_now is None or ts > self.event_now:
                    self.event_now = ts
                    self._prune(ts - self.window_ms)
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

    def _prune(self, cutoff: int) -> None:
        """Drop what fell out of the rolling event-time window (deques are close to event order)."""
        for dq in (self.ref, self.labels, *self.scored.values()):
            while dq and _event_ms(dq[0]) < cutoff:
                dq.popleft()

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

    def _path(self, now: int) -> dict[str, Any]:
        """Data path strip: median hold of the records a pipeline buffered (both stamps in its own time), seconds since the last post.
        No delivery delay: pipeline stamps follow the simulated event clock, which the live generator floors to a minute."""
        return {"hold_s": {p: _median(d) for p, d in self.holds.items()},
                "age_s": {s: None if t is None else round((now - t) / 1000.0, 1) for s, t in self.last_post.items()}}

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
            end = self.event_now or 0
            path = self._path(now)
        since, until = end - self.window_ms, end - self.horizon_ms
        result: dict[str, Any] = {}
        for p in PIPES:
            raw = measure.score(self.cfg, ref, outs[p], labels, since_ms=since, until_ms=until)
            raw["dup_leaked"] = dups[p]
            result[p] = {**measure.summarise([raw]), "awaiting": raw["awaiting"]}
        result["truth_records"] = self.counts["truth"]
        result["window_min"], result["horizon_s"] = self.web["score_window_min"], self.web["final_horizon_s"]
        result["path"] = path
        self._metrics, self._metrics_at = result, now
        return result

    # snapshot -----------------------------------------------------------------------------------------------------

    def save(self, folder: Path) -> Path:
        """Write the window atomically; a restart reloads it."""
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / self.web["snapshot_file"]
        with self.lock:
            data = {"v": 2, "saved": self.clock(), "ref": list(self.ref), "labels": list(self.labels),
                    "scored": {p: list(d) for p, d in self.scored.items()}, "dups": self.dups, "counts": self.counts, "event_now": self.event_now,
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
            self.event_now = data.get("event_now") or max((_event_ms(e) for e in self.ref), default=None)
            self.health.update(data["health"])
            self.feed.extend(data["feed"])
            self.ref_warm_ms = int(float(self.web.get("ref_warm_s", 0)) * 1000)
            self.version += 1
        return True
