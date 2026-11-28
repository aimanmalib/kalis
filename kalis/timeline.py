"""Event-time decision ledger shared by the geofence and trip engines (PRD 4.5, ADR 0004, ADR 0005).

A subclass supplies a per-point state machine: `_blank()` (state before any point), `_prepare(rec)` (the point's input, or
None to skip it), `_step(state, item, ts)` -> (new state, fired decisions) and `_payload(ev)` (the envelope payload).

Event-time mode: points are kept per device in event-time order for `history_min`, with the state after each point. A late
point is inserted where it belongs and the machine re-runs from there; decisions that no longer come out are retracted, new
ones come out provisional. `finalize()` makes a provisional decision final once the device watermark has passed its
`final_ts` by `finality_s` and the device is not held; `flush()` (end of input) makes the rest final. `shift()` moves the
not-yet-final part of a device's track in time (clock skew correction) and re-runs it.

Arrival mode (`event_time=False`, the naive pipeline): points are taken as they arrive, decisions are final at once and
nothing is retracted.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field
from typing import Any

from kalis.schema import envelope


@dataclass
class Decision:
    id: str
    ts_event: int
    final_ts: int  # finality is counted from here
    confirm: tuple[int, int]  # key of the point that confirmed it
    data: dict[str, Any]
    status: str = "pending"  # pending (not yet published) | provisional | final


# a fired decision from `_step`: (id suffix, event time, finality time, data)
Fired = tuple[str, int, int, dict[str, Any]]


@dataclass
class _Track:
    keys: list[tuple[int, int]] = field(default_factory=list)  # (ts_event, arrival counter), sorted
    items: list[Any] = field(default_factory=list)
    states: list[Any] = field(default_factory=list)  # state after each point
    base: Any = None  # state before keys[0]
    events: list[Decision] = field(default_factory=list)  # current decisions, by confirm key
    published: dict[str, Decision] = field(default_factory=dict)  # what consumers were told, by id
    max_ts: int = -1


class Timeline:
    """`add(rec, now)` -> envelopes; `finalize(dev, watermark, hold, now)`; `shift(dev, delta_ms, now)`; `flush(now)`."""

    kind = "event"

    def __init__(self, cfg: dict[str, Any], pipeline: str, event_time: bool = True):
        self.pipeline = pipeline
        self.event_time = event_time
        self.finality_ms = int(cfg["finality_s"] * 1000)
        self.history_ms = int(cfg["history_min"] * 60_000)
        self.tracks: dict[str, _Track] = {}
        self.counter = 0
        self.counts = dict.fromkeys(("provisional", "final", "retract", "retract_after_final"), 0)

    # ---- supplied by subclasses ----

    def _blank(self) -> Any:
        raise NotImplementedError

    def _prepare(self, rec: dict[str, Any]) -> Any:
        raise NotImplementedError

    def _step(self, state: Any, item: Any, ts: int) -> tuple[Any, list[Fired]]:
        raise NotImplementedError

    def _payload(self, ev: Decision) -> dict[str, Any]:
        raise NotImplementedError

    # ---- shared ----

    def _env(self, dev: str, ev: Decision, status: str, now: int) -> dict[str, Any]:
        self.counts[status] += 1
        return envelope(self.kind, self.pipeline, dev, ev.ts_event, now, {"id": ev.id, **self._payload(ev), "status": status})

    def add(self, rec: dict[str, Any], now: int, publish: bool = True) -> list[dict[str, Any]]:
        """Place one record. With `publish=False` the decisions change but nothing is announced until `publish()`."""
        if rec.get("quality") == "jump":
            return []
        item = self._prepare(rec)
        if item is None:
            return []
        dev, ts = rec["device_id"], int(rec["ts_event"])
        tr = self.tracks.get(dev)
        if tr is None:
            tr = self.tracks[dev] = _Track(base=self._blank())
        self.counter += 1
        key = (ts, self.counter)
        if not self.event_time:
            tr.base, fired = self._step(tr.base, item, ts)
            tr.max_ts = max(tr.max_ts, ts)
            return [self._env(dev, Decision(f"{dev}:{sfx}", t, ft, key, data), "final", now) for sfx, t, ft, data in fired]
        if tr.max_ts >= 0 and ts < tr.max_ts - self.history_ms:
            return []  # older than the history kept: cannot be placed
        i = bisect.bisect(tr.keys, key)
        tr.keys.insert(i, key)
        tr.items.insert(i, item)
        tr.states.insert(i, tr.base)
        tr.max_ts = max(tr.max_ts, ts)
        self._rerun(dev, tr, i)
        self._trim(tr)
        return self.publish(dev, now) if publish else []

    def _rerun(self, dev: str, tr: _Track, i: int) -> None:
        """Re-run the state machine from point i; decisions confirmed before it stand, the rest are replaced."""
        if i >= len(tr.keys):
            return
        state = tr.states[i - 1] if i else tr.base
        start = tr.keys[i]
        events = [e for e in tr.events if e.confirm < start]
        known = {e.id: e for e in tr.events if e.confirm >= start}
        for j in range(i, len(tr.keys)):
            state, fired = self._step(state, tr.items[j], tr.keys[j][0])
            tr.states[j] = state
            for sfx, ts, final_ts, data in fired:
                ev = Decision(f"{dev}:{sfx}", ts, final_ts, tr.keys[j], data)
                prev = known.get(ev.id) or tr.published.get(ev.id)
                if prev is not None:
                    prev.confirm, prev.final_ts = ev.confirm, ev.final_ts
                    ev = prev
                events.append(ev)
        tr.events = events

    def publish(self, dev: str, now: int) -> list[dict[str, Any]]:
        """Tell consumers what changed since the last publish: retract what is gone, announce what is new."""
        tr = self.tracks.get(dev)
        if tr is None or not self.event_time:
            return []
        current = {e.id for e in tr.events}
        out = []
        for gone in sorted((e for i, e in tr.published.items() if i not in current), key=lambda e: e.confirm):
            if gone.status == "final":
                self.counts["retract_after_final"] += 1
            out.append(self._env(dev, gone, "retract", now))
            gone.status = "pending"
            del tr.published[gone.id]
        for ev in tr.events:
            if ev.id not in tr.published:
                ev.status = "provisional"
                tr.published[ev.id] = ev
                out.append(self._env(dev, ev, "provisional", now))
        return out

    def _trim(self, tr: _Track) -> None:
        cut = bisect.bisect_left(tr.keys, (tr.max_ts - self.history_ms, -1))
        if cut:
            tr.base = tr.states[cut - 1]
            del tr.keys[:cut], tr.items[:cut], tr.states[:cut]
            floor = tr.keys[0] if tr.keys else (tr.max_ts, math.inf)
            done = [e for e in tr.events if e.status == "final" and e.confirm < floor]
            for ev in done:
                tr.published.pop(ev.id, None)
            tr.events = [e for e in tr.events if not (e.status == "final" and e.confirm < floor)]

    def shift(self, dev: str, delta_ms: int, now: int, publish: bool = True) -> list[dict[str, Any]]:
        """Move every point after the device's newest final decision by `delta_ms` and re-run (clock skew correction).

        Final decisions stand; what was provisional is re-decided on the corrected times (retract + new when it moved).
        """
        tr = self.tracks.get(dev)
        if tr is None or not delta_ms or not self.event_time or not tr.keys:
            return []
        finals = [e.confirm for e in tr.events if e.status == "final"]
        i = bisect.bisect_right(tr.keys, max(finals)) if finals else 0
        if i >= len(tr.keys):
            return []
        floor = tr.keys[i - 1][0] + 1 if i else -math.inf  # shifted points stay after the last final decision
        tail = sorted(zip(((int(max(ts + delta_ms, floor)), c) for ts, c in tr.keys[i:]), tr.items[i:]))
        tr.keys[i:], tr.items[i:] = [k for k, _ in tail], [it for _, it in tail]
        tr.states[i:] = [tr.base] * (len(tr.keys) - i)
        tr.max_ts = tr.keys[-1][0]
        self._rerun(dev, tr, i)
        return self.publish(dev, now) if publish else []

    def finalize(self, dev: str, watermark: int | None, hold: bool, now: int) -> list[dict[str, Any]]:
        """Publish, then make final the decisions of `dev` the watermark passed by `finality_s`.

        `hold` (the device is silent, or late records are still arriving) defers both: no decision is announced or
        made final while the picture can still change.
        """
        tr = self.tracks.get(dev)
        if tr is None or watermark is None or hold or not self.event_time:
            return []
        out = self.publish(dev, now)
        for ev in tr.events:
            if ev.status == "provisional" and ev.final_ts + self.finality_ms <= watermark:
                ev.status = "final"
                out.append(self._env(dev, ev, "final", now))
        return out

    def flush(self, now: int) -> list[dict[str, Any]]:
        """End of input: nothing else can arrive, so every provisional decision is final."""
        out = []
        for dev, tr in self.tracks.items():
            out.extend(self.publish(dev, now))
            for ev in tr.events:
                if ev.status == "provisional":
                    ev.status = "final"
                    out.append(self._env(dev, ev, "final", now))
        return out
