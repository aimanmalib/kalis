"""Small spherical geometry helpers (metres, degrees). No map library needed for distances this short."""

from __future__ import annotations

import math
from typing import Any

EARTH_M = 6_371_008.8


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def destination(lat: float, lon: float, bearing: float, dist_m: float) -> tuple[float, float]:
    """Point `dist_m` metres from (lat, lon) along `bearing` degrees."""
    p1, l1 = math.radians(lat), math.radians(lon)
    th, d = math.radians(bearing), dist_m / EARTH_M
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(th))
    l2 = l1 + math.atan2(math.sin(th) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540.0) % 360.0 - 180.0


def site_centre(feature: dict[str, Any]) -> tuple[float, float]:
    """(lon, lat) centre of a site: the point itself, or the mean of a polygon's outer ring."""
    geom = feature["geometry"]
    if geom["type"] == "Point":
        lon, lat = geom["coordinates"][:2]
        return float(lon), float(lat)
    ring = geom["coordinates"][0]
    pts = ring[:-1] if ring[0] == ring[-1] else ring
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def _local_xy(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    """Equirectangular metres around (lat0, lon0); accurate to well under a metre across a few kilometres."""
    k = math.radians(1.0) * EARTH_M
    return (lon - lon0) * k * math.cos(math.radians(lat0)), (lat - lat0) * k


def polygon_signed_distance_m(ring: list[list[float]], lat: float, lon: float) -> float:
    """Distance in metres from (lat, lon) to a GeoJSON ring's edge: negative inside, positive outside."""
    pts = [_local_xy(lat, lon, p[1], p[0]) for p in ring]
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    inside = False
    best = math.inf
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if (y1 > 0) != (y2 > 0) and 0 < (x2 - x1) * (0 - y1) / (y2 - y1) + x1:
            inside = not inside
        dx, dy = x2 - x1, y2 - y1
        seg = dx * dx + dy * dy
        t = 0.0 if seg == 0 else max(0.0, min(1.0, -(x1 * dx + y1 * dy) / seg))
        best = min(best, math.hypot(x1 + t * dx, y1 + t * dy))
    return -best if inside else best
