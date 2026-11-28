"""Fetch the backup routes once from the public OSRM demo server and store them in `config/routes/`.

Run by hand, once: `uv run --frozen python tools/fetch_routes.py`. It sends one request per route in
`config/routes/plan.json` (never more than `max_requests`) and skips routes already on disk, so a second run sends
nothing. The stored files are what the generator reads; the network is never used at run time.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kalis.geo import haversine_m, site_centre  # noqa: E402

ROUTES = ROOT / "config" / "routes"


def _sites() -> dict[str, dict]:
    data = json.loads((ROOT / "config" / "geofences.geojson").read_text(encoding="utf-8"))
    return {f["properties"]["id"]: f for f in data["features"]}


def _nearest_index(coords: list[list[float]], start: int, lon: float, lat: float) -> int:
    best, best_d = start, float("inf")
    for i in range(start, len(coords)):
        d = haversine_m(lat, lon, coords[i][1], coords[i][0])
        if d < best_d:
            best, best_d = i, d
    return best


def to_feature(route_id: str, stops: list[str], osrm: dict, attribution: str) -> dict:
    """Turn one OSRM answer into a LineString with per-segment seconds and the vertex index of every stop."""
    route = osrm["routes"][0]
    coords = [[round(x, 6), round(y, 6)] for x, y in route["geometry"]["coordinates"]]
    stop_index, at = [], 0
    for wp in osrm["waypoints"]:
        at = _nearest_index(coords, at, *wp["location"])
        stop_index.append(at)
    seconds = []
    for leg_no, leg in enumerate(route["legs"]):
        a, b = stop_index[leg_no], stop_index[leg_no + 1]
        leg_m = sum(haversine_m(coords[i][1], coords[i][0], coords[i + 1][1], coords[i + 1][0]) for i in range(a, b))
        speed = leg_m / leg["duration"] if leg["duration"] > 0 else 8.0
        for i in range(a, b):
            seg_m = haversine_m(coords[i][1], coords[i][0], coords[i + 1][1], coords[i + 1][0])
            seconds.append(round(seg_m / speed, 2))
    return {"type": "Feature",
            "properties": {"id": route_id, "stops": stops, "stop_index": stop_index, "segment_s": seconds,
                           "distance_m": round(route["distance"]), "attribution": attribution},
            "geometry": {"type": "LineString", "coordinates": coords}}


def main() -> int:
    plan = json.loads((ROUTES / "plan.json").read_text(encoding="utf-8"))
    sites = _sites()
    sent = 0
    for route_id, stops in plan["routes"].items():
        out = ROUTES / f"{route_id}.geojson"
        if out.exists():
            continue
        if sent >= plan["max_requests"]:
            print(f"stopped: request budget {plan['max_requests']} used", file=sys.stderr)
            return 1
        pts = ";".join("{:.6f},{:.6f}".format(*site_centre(sites[s])) for s in stops)
        url = f"{plan['osrm_url']}{pts}?overview=full&geometries=geojson"
        req = urllib.request.Request(url, headers={"User-Agent": "kalis-route-fetch/0.1"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            answer = json.load(resp)
        sent += 1
        if answer.get("code") != "Ok":
            print(f"{route_id}: OSRM said {answer.get('code')}", file=sys.stderr)
            return 1
        feature = to_feature(route_id, stops, answer, plan["attribution"])
        out.write_text(json.dumps(feature, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"{route_id}: {feature['properties']['distance_m']} m, {len(feature['geometry']['coordinates'])} points")
        time.sleep(1.0)  # one request per second: the demo server's usage policy
    print(f"requests sent: {sent}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
