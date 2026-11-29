"""The dashboard's "Try it" scenario (ADR 0036): one truck, one customer site, one dead zone the visitor sizes.

The truck drives into the site, parks, loses coverage, and leaves while it is still out of coverage. When it reconnects it
sends live positions again and then flushes its backlog, oldest first, the way trackers built to India's AIS-140 standard
send stored "history" packets. The visitor picks the outage length and whether the backlog also carries duplicates, a GPS
jump or a shuffled order.

The disturbed records go, in arrival order, through the same NaivePipeline and KalisPipeline the blocks in Condense run,
and both are scored with kalis.measure against the clean copy. Nothing here reads Kafka or touches the live state; every
value that shapes the scenario lives in config/web.json under `try`.
"""

from __future__ import annotations

import math
import random
from functools import lru_cache
from typing import Any

from kalis import config, measure, stream
from kalis.geofence import load_sites
from kalis.naive import NaivePipeline
from kalis.pipeline import KalisPipeline
from kalis.schema import envelope

EARTH_M_PER_DEG_LAT = 111_320.0


class TryError(ValueError):
    """A request outside the bounds in config/web.json `try`."""


def _offset(lat: float, lon: float, east_m: float, north_m: float) -> tuple[float, float]:
    return (lat + north_m / EARTH_M_PER_DEG_LAT,
            lon + east_m / (EARTH_M_PER_DEG_LAT * math.cos(math.radians(lat))))


def _site(geo: dict[str, Any], site_id: str) -> tuple[float, float, str]:
    for f in geo["features"]:
        if f["properties"]["id"] == site_id:
            lon, lat = f["geometry"]["coordinates"][:2]
            return float(lat), float(lon), f["properties"]["name"]
    raise TryError(f"unknown site {site_id}")


def clean_track(t: dict[str, Any], lat0: float, lon0: float) -> list[dict[str, Any]]:
    """1 Hz records: drive in from the west, park at the site, drive out to the east."""
    v = float(t["speed_kmh"]) / 3.6
    approach, park, leave = int(t["approach_s"]), int(t["park_s"]), int(t["leave_s"])
    recs = []
    for i in range(approach + park + leave):
        if i < approach:
            east, speed = -(approach - i) * v, float(t["speed_kmh"])
        elif i < approach + park:
            east, speed = 0.0, 0.0
        else:
            east, speed = (i - approach - park + 1) * v, float(t["speed_kmh"])
        lat, lon = _offset(lat0, lon0, east, 0.0)
        recs.append({"device_id": t["device"], "seq": i, "ts_event": int(t["start_ms"]) + i * 1000,
                     "lat": round(lat, 6), "lon": round(lon, 6), "speed_kmh": speed, "heading": 90.0,
                     "ignition": speed > 0 or i < approach + 10})
    return recs


def arrivals(t: dict[str, Any], recs: list[dict[str, Any]], outage_s: int, dups: bool, jump: bool,
             shuffle: bool) -> tuple[list[dict[str, Any]], dict[str, int], dict[str, int]]:
    """Disturbed records as envelopes in arrival order, the outage and flush window (ms) and record counts."""
    rng = random.Random(int(t["seed"]))
    start = recs[0]["ts_event"]
    gone = start + (int(t["approach_s"]) + int(t["outage_after_park_s"])) * 1000
    back = gone + outage_s * 1000
    lat_ms, gap_ms = int(t["latency_ms"]), int(t["flush_gap_ms"])
    sends: list[tuple[int, dict[str, Any]]] = []
    backlog = []
    for r in recs:
        if gone <= r["ts_event"] < back:
            backlog.append(r)
        else:
            sends.append((r["ts_event"] + lat_ms, r))
    if jump and backlog:
        first = len(backlog) // 3
        for k in range(first, min(len(backlog), first + int(t["jump_records"]))):
            r = dict(backlog[k])
            r["lat"], r["lon"] = _offset(r["lat"], r["lon"], float(t["jump_m"]), float(t["jump_m"]) / 2)
            backlog[k] = r
    order = list(backlog)
    if shuffle:
        rng.shuffle(order)
    flush_at = back + int(t["flush_after_s"]) * 1000
    last = flush_at
    for k, r in enumerate(order):
        at = flush_at + k * gap_ms
        sends.append((at, r))
        last = max(last, at)
        if dups:
            sends.append((at + int(t["dup_delay_s"]) * 1000, r))
            last = max(last, at + int(t["dup_delay_s"]) * 1000)
    sends.sort(key=lambda s: s[0])
    envs = [envelope("record", "truth", r["device_id"], r["ts_event"], at, dict(r)) for at, r in sends]
    window = {"from": gone, "to": back, "flush_from": flush_at, "flush_to": last}
    counts = {"sent": len(envs), "live": len(recs) - len(backlog), "backlog": len(backlog),
              "duplicates": len(backlog) if dups else 0}
    return envs, window, counts


def _verdicts(cfg: dict[str, Any], out: list[dict[str, Any]], ref: list[dict[str, Any]]) -> dict[str, list]:
    tol = int(cfg["match_tolerance_s"] * 1000)
    key = lambda e: (e["device"], e["site_id"], e["type"])
    pairs, fp, fn = measure.match(measure.standing(out, "event"), measure.standing(ref, "event"), key, "ts_event", tol)
    return {"correct": [o["id"] for o, _ in pairs], "false": [o["id"] for o in fp],
            "missed": [{"type": r["type"], "site": r["site_id"], "ts_event": r["ts_event"]} for r in fn]}


def _alerts(envs: list[dict[str, Any]], verdict: dict[str, list]) -> list[dict[str, Any]]:
    """One row per alert a dispatcher saw, with every message about it (provisional, final, withdrawn) in send order."""
    rows: dict[str, dict[str, Any]] = {}
    for e in envs:
        if e["kind"] != "event":
            continue
        p = e["payload"]
        row = rows.setdefault(p["id"], {"type": p["type"], "site": p["site_id"], "ts_event": p["ts_event"], "steps": []})
        row["steps"].append({"status": p["status"], "ts_shown": e["ts_emit"]})
    for eid, row in rows.items():
        last = row["steps"][-1]["status"]
        row["verdict"] = ("withdrawn" if last == "retract" else "provisional" if last == "provisional"
                          else "correct" if eid in verdict["correct"] else "false")
    return sorted(rows.values(), key=lambda r: r["steps"][0]["ts_shown"])


def bounds() -> dict[str, int]:
    """Outage slider bounds for the page, from config/web.json `try`."""
    t = config.load_json("web.json")["try"]
    return {"min": 0, "max": int(t["outage_max_s"]), "step": int(t["outage_step_s"]), "default": int(t["outage_default_s"])}


@lru_cache(maxsize=256)
def run(outage_s: int, dups: bool, jump: bool, shuffle: bool) -> dict[str, Any]:
    """Both pipelines over one disturbed track; the whole input space is small, so every answer is cached."""
    web, cfg = config.load_json("web.json"), config.settings()
    t, b = web["try"], bounds()
    if not (b["min"] <= outage_s <= b["max"]) or outage_s % b["step"]:
        raise TryError("outage_s out of range")
    geo = config.load_json("geofences.geojson")
    lat0, lon0, name = _site(geo, t["site_id"])
    recs = clean_track(t, lat0, lon0)
    envs, window, counts = arrivals(t, recs, outage_s, dups, jump, shuffle)
    sites = load_sites(geo)
    canon = stream.canonical_map(config.load_json("kit-map.json"))
    ref = measure.reference(cfg, sites, recs)
    naive, kalis = NaivePipeline(cfg, canon, geo), KalisPipeline(cfg, canon, geo)
    out_n: list[dict[str, Any]] = []
    out_k: list[dict[str, Any]] = []
    for env in envs:
        out_n.extend(naive.feed(env))
        out_k.extend(kalis.feed(env))
    out_k.extend(kalis.flush())
    v_n, v_k = _verdicts(cfg, out_n, ref), _verdicts(cfg, out_k, ref)
    start = recs[0]["ts_event"]
    approach, park = int(t["approach_s"]), int(t["park_s"])
    return {
        "params": {"outage_s": outage_s, "dups": dups, "jump": jump, "shuffle": shuffle},
        "tz": web["time_zone"], "device": t["device"], "site": {"id": t["site_id"], "name": name},
        "start_ms": start, "end_ms": max(e["ts_emit"] for e in envs),
        "trip": {"arrive": start + approach * 1000, "leave": start + (approach + park) * 1000,
                 "end": recs[-1]["ts_event"]},
        "outage": window if outage_s else None, "records": counts, "rows_visible": int(t["rows_visible"]),
        "rules": {"match_tolerance_s": cfg["match_tolerance_s"], "finality_s": cfg["finality_s"]},
        "truth": [{"type": e["type"], "site": e["site_id"], "ts_event": e["ts_event"]} for e in measure.standing(ref, "event")],
        "naive": {"alerts": _alerts(out_n, v_n), "false": len(v_n["false"]), "missed": v_n["missed"]},
        "kalis": {"alerts": _alerts(out_k, v_k), "false": len(v_k["false"]), "missed": v_k["missed"],
                  "withdrawn": sum(1 for e in out_k if e["kind"] == "event" and e["payload"]["status"] == "retract")},
    }
