"""Ingest checks for `POST /ingest/<token>/<stream>`: token, size, schema, rate limit, client address.

The body is what a Condense HTTPS output posts: one envelope, a JSON array of envelopes, or JSON lines.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import os
import time
from pathlib import Path
from typing import Any

from kalis.schema import ENVELOPE_VERSION, KINDS, PIPELINES

TOKEN_ENV = "KALIS_INGEST_TOKEN"
TOKEN_FILE_ENV = "KALIS_INGEST_TOKEN_FILE"
# Which envelope kinds each ingest stream may carry (truth carries the Split's secondary branch).
STREAM_KINDS = {
    "kalis": {"record", "event", "trip", "health", "quarantine"},
    "naive": {"record", "event", "trip", "health", "quarantine"},
    "truth": {"truth", "label", "record"},
}


class IngestError(Exception):
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status = status
        self.reason = reason


def load_token() -> str | None:
    """Runtime only: `KALIS_INGEST_TOKEN`, or a file named by `KALIS_INGEST_TOKEN_FILE`. Never from the repo."""
    token = os.environ.get(TOKEN_ENV, "").strip()
    if not token and os.environ.get(TOKEN_FILE_ENV):
        token = Path(os.environ[TOKEN_FILE_ENV]).read_text(encoding="utf-8").strip()
    return token or None


def token_ok(expected: str | None, given: str) -> bool:
    return bool(expected) and hmac.compare_digest(expected.encode(), given.encode())


def parse_body(raw: bytes, max_items: int) -> list[Any]:
    """One object, an array, or JSON lines -> list of decoded items (422 when nothing decodes as JSON)."""
    text = raw.decode("utf-8", errors="strict").strip() if raw else ""
    if not text:
        raise IngestError(422, "empty body")
    try:
        data = json.loads(text)
        items = data if isinstance(data, list) else [data]
    except json.JSONDecodeError:
        try:
            items = [json.loads(line) for line in text.splitlines() if line.strip()]
        except json.JSONDecodeError as err:
            raise IngestError(422, f"body is not JSON: line {err.lineno}") from None
    if len(items) > max_items:
        raise IngestError(413, f"more than {max_items} envelopes in one post")
    return items


def check_envelope(env: Any, stream: str) -> dict[str, Any]:
    """Validate one envelope against the envelope schema; raise 422 with the first problem found."""
    if not isinstance(env, dict):
        raise IngestError(422, "envelope is not an object")
    if env.get("v") != ENVELOPE_VERSION:
        raise IngestError(422, f"envelope version must be {ENVELOPE_VERSION}")
    kind, pipeline = env.get("kind"), env.get("pipeline")
    if kind not in KINDS or pipeline not in PIPELINES:
        raise IngestError(422, "unknown kind or pipeline")
    if kind not in STREAM_KINDS[stream]:
        raise IngestError(422, f"kind {kind} does not belong on stream {stream}")
    if stream != "truth" and pipeline != stream:
        raise IngestError(422, f"pipeline {pipeline} posted to stream {stream}")
    if not isinstance(env.get("payload"), dict):
        raise IngestError(422, "payload is not an object")
    if not isinstance(env.get("ts_emit"), int) or isinstance(env.get("ts_emit"), bool):
        raise IngestError(422, "ts_emit is not an integer")
    ts = env.get("ts_event")
    if ts is not None and (not isinstance(ts, int) or isinstance(ts, bool)):
        raise IngestError(422, "ts_event is not an integer")
    dev = env.get("device_id")
    if dev is not None and (not isinstance(dev, str) or not 0 < len(dev) <= 64):
        raise IngestError(422, "device_id is not a short string")
    if kind in ("record", "truth"):
        p = env["payload"]
        if not all(isinstance(p.get(k), (int, float)) and not isinstance(p.get(k), bool) for k in ("lat", "lon")):
            raise IngestError(422, "record without numeric lat and lon")
    return env


class RateLimiter:
    """Token bucket per key (ingest token + client address)."""

    def __init__(self, rate_per_s: float, burst: float, clock=time.monotonic):
        self.rate, self.burst, self.clock = float(rate_per_s), float(burst), clock
        self._buckets: dict[str, tuple[float, float]] = {}

    def allow(self, key: str) -> bool:
        now = self.clock()
        level, last = self._buckets.get(key, (self.burst, now))
        level = min(self.burst, level + (now - last) * self.rate)
        if level < 1.0:
            self._buckets[key] = (level, now)
            return False
        self._buckets[key] = (level - 1.0, now)
        if len(self._buckets) > 10000:  # bounded memory under address churn
            self._buckets.pop(next(iter(self._buckets)))
        return True


class ClientAddress:
    """`cf-connecting-ip` is trusted only when the TCP peer is a Cloudflare address (house rule)."""

    def __init__(self, ranges: list[str]):
        self.nets = [ipaddress.ip_network(r) for r in ranges]

    def from_cloudflare(self, peer: str | None) -> bool:
        try:
            ip = ipaddress.ip_address(peer or "")
        except ValueError:
            return False
        return any(ip in net for net in self.nets)

    def resolve(self, peer: str | None, cf_header: str | None) -> str:
        if cf_header and self.from_cloudflare(peer):
            return cf_header.strip()
        return peer or "unknown"
