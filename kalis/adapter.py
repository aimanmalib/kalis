"""Starter-kit message -> canonical record, driven by `config/kit-map.json`.

A boolean field may be sent as a word: the field's `true` / `false` lists in the map (lower case) say which words count.

A message that lacks a usable device id, event time or position is not dropped silently: it becomes a
quarantine result with a reason code, which the correct mode later emits as `kind=quarantine`.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from kalis.schema import CANONICAL_FIELDS

_MISSING = object()
_TS_FACTOR = {"ms": 1, "s": 1000, "us": 0.001, "ns": 0.000001}


@dataclass(frozen=True)
class Adapted:
    record: dict[str, Any] | None = None
    reason: str | None = None

    @property
    def ok(self) -> bool:
        return self.record is not None


class _Reject(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def get_path(doc: Any, path: str) -> Any:
    """Follow a dot path (`a.b.0.c`); returns a sentinel when any step is missing."""
    cur = doc
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.lstrip("-").isdigit() and -len(cur) <= int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return _MISSING
    return cur


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None or value is _MISSING:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _ts_ms(value: Any, unit: str, valid: list[int]) -> int:
    if value is _MISSING or value is None:
        raise _Reject("missing_ts")
    if unit == "iso":
        if not isinstance(value, str):
            raise _Reject("invalid_ts")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise _Reject("invalid_ts") from None
        if parsed.tzinfo is None:
            raise _Reject("invalid_ts")
        ms = int(round(parsed.timestamp() * 1000))
    else:
        num = _number(value)
        if num is None or unit not in _TS_FACTOR:
            raise _Reject("invalid_ts")
        ms = int(round(num * _TS_FACTOR[unit]))
    if not valid[0] <= ms <= valid[1]:
        raise _Reject("invalid_ts")
    return ms


def _position(lat: Any, lon: Any) -> tuple[float, float]:
    if lat is _MISSING or lon is _MISSING or lat is None or lon is None:
        raise _Reject("missing_position")
    la, lo = _number(lat), _number(lon)
    if la is None or lo is None or not -90 <= la <= 90 or not -180 <= lo <= 180:
        raise _Reject("invalid_position")
    if la == 0 and lo == 0:
        raise _Reject("null_island")
    return la, lo


def _optional(value: Any, kind: str, scale: float = 1.0, spec: dict[str, Any] | None = None) -> Any:
    if value is _MISSING or value is None:
        return None
    if kind == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and spec:
            word = value.strip().lower()
            if word in spec.get("true", []):
                return True
            if word in spec.get("false", []):
                return False
        return None
    if kind == "int":
        num = _number(value)
        return int(num) if num is not None and num == int(num) else None
    num = _number(value)
    return num * scale if num is not None else None


def adapt(message: bytes | str | dict[str, Any], kit_map: dict[str, Any]) -> Adapted:
    """Map one raw message to the canonical record, or to a quarantine reason."""
    try:
        doc = json.loads(message) if isinstance(message, (bytes, str)) else message
    except (ValueError, UnicodeDecodeError):
        return Adapted(reason="not_json")
    if not isinstance(doc, dict):
        return Adapted(reason="not_object")
    fields = kit_map["fields"]
    pick = {name: get_path(doc, spec["path"]) for name, spec in fields.items()}
    try:
        device = pick.get("device_id", _MISSING)
        if device is _MISSING or device is None or isinstance(device, (bool, dict, list)) or str(device).strip() == "":
            raise _Reject("missing_device_id")
        ts = _ts_ms(pick.get("ts_event", _MISSING), fields["ts_event"].get("unit", "ms"), kit_map["ts_valid_range_ms"])
        lat, lon = _position(pick.get("lat", _MISSING), pick.get("lon", _MISSING))
    except _Reject as rej:
        return Adapted(reason=rej.reason)
    record = {
        "device_id": str(device).strip(),
        "ts_event": ts,
        "lat": lat,
        "lon": lon,
        "speed_kmh": _optional(pick.get("speed_kmh", _MISSING), "float", fields.get("speed_kmh", {}).get("scale", 1.0)),
        "heading": _optional(pick.get("heading", _MISSING), "float"),
        "seq": _optional(pick.get("seq", _MISSING), "int"),
        "ignition": _optional(pick.get("ignition", _MISSING), "bool", spec=fields.get("ignition")),
    }
    return Adapted(record={k: record[k] for k in CANONICAL_FIELDS})


def with_ingest(record: dict[str, Any], ts_ingest: int, src: dict[str, Any] | None) -> dict[str, Any]:
    """Attach arrival metadata (`ts_ingest` ms, `src` topic/partition/offset) to a canonical record."""
    return {**record, "ts_ingest": ts_ingest, "src": src}
