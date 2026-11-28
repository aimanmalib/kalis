"""Schematic map: routes and geofences from `config/` projected into one SVG viewBox (no tiles; ADR 0009)."""

from __future__ import annotations

import math
from typing import Any

from kalis.geo import destination


class Projection:
    """Equirectangular projection around the data's centre latitude, fitted to a width x height box."""

    def __init__(self, points: list[tuple[float, float]], width: int, height: int, pad: int):
        lats, lons = [p[0] for p in points], [p[1] for p in points]
        self.k = math.cos(math.radians((min(lats) + max(lats)) / 2))
        self.lat_max, self.lon_min = max(lats), min(lons)
        span_x = (max(lons) - self.lon_min) * self.k or 1e-6
        span_y = (self.lat_max - min(lats)) or 1e-6
        self.scale = min((width - 2 * pad) / span_x, (height - 2 * pad) / span_y)
        self.off_x = (width - span_x * self.scale) / 2
        self.off_y = (height - span_y * self.scale) / 2

    def xy(self, lat: float, lon: float) -> tuple[float, float]:
        return (round(self.off_x + (lon - self.lon_min) * self.k * self.scale, 1),
                round(self.off_y + (self.lat_max - lat) * self.scale, 1))

    def params(self) -> dict[str, float]:
        """What the browser needs to place vehicles with the same projection."""
        return {"k": self.k, "lat_max": self.lat_max, "lon_min": self.lon_min, "scale": self.scale,
                "off_x": self.off_x, "off_y": self.off_y}


def _site_ring(feature: dict[str, Any]) -> list[tuple[float, float]]:
    geom = feature["geometry"]
    if geom["type"] == "Polygon":
        return [(lat, lon) for lon, lat in geom["coordinates"][0]]
    lon, lat = geom["coordinates"]
    r = float(feature["properties"].get("radius_m", 100))
    return [destination(lat, lon, b, r) for b in range(0, 360, 15)]


def build(routes: list[dict[str, Any]], sites_geojson: dict[str, Any], box: dict[str, int]) -> dict[str, Any]:
    """Route polylines and site outlines as SVG path data, plus the projection for live points."""
    lines = [[(lat, lon) for lon, lat in r["geometry"]["coordinates"]] for r in routes]
    rings = [(_site_ring(f), f["properties"]) for f in sites_geojson["features"]]
    pts = [p for line in lines for p in line] + [p for ring, _ in rings for p in ring]
    proj = Projection(pts, box["width"], box["height"], box["pad"])

    def path(points: list[tuple[float, float]], close: bool = False) -> str:
        xy = [proj.xy(*p) for p in points]
        d = "M" + " L".join(f"{x},{y}" for x, y in xy)
        return d + (" Z" if close else "")

    sites = []
    for ring, props in rings:
        cx, cy = proj.xy(sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
        sites.append({"id": props["id"], "name": props["name"], "class": props["class"], "d": path(ring, True),
                      "cx": cx, "cy": cy})
    return {"width": box["width"], "height": box["height"], "routes": [path(line) for line in lines],
            "sites": sites, "proj": proj.params()}
