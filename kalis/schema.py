"""Canonical record and the message envelope shared by every Kalis mode (PRD 4.2 and 4.8)."""

from __future__ import annotations

from typing import Any

CANONICAL_FIELDS = ("device_id", "ts_event", "lat", "lon", "speed_kmh", "heading", "seq", "ignition")
REQUIRED_FIELDS = ("device_id", "ts_event", "lat", "lon")
KINDS = ("record", "truth", "label", "event", "trip", "health", "quarantine")
PIPELINES = ("kalis", "naive", "truth")
ENVELOPE_VERSION = 1


def envelope(kind: str, pipeline: str, device_id: str | None, ts_event: int | None,
             ts_emit: int, payload: dict[str, Any]) -> dict[str, Any]:
    """Wrap a payload in the envelope every topic carries, so one Split rule can route by `kind`."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind: {kind}")
    if pipeline not in PIPELINES:
        raise ValueError(f"unknown pipeline: {pipeline}")
    return {"v": ENVELOPE_VERSION, "kind": kind, "pipeline": pipeline, "device_id": device_id,
            "ts_event": ts_event, "ts_emit": ts_emit, "payload": payload}
