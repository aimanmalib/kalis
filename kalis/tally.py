"""One count line on stderr every `kafka.tally_s` seconds, so a block's Logs tab in Condense shows the role at work (ADR 0017).

The counts are cumulative since the role started. They come only from what the role reads and writes: records out of order
(`order=late`), GPS jumps (`quality=jump`), geofence alerts (`kind=event`), quarantined input, and the duplicates the corrector
dropped (the latest per-device total its `health` envelopes carry). Nothing here reads `kind=truth` or `kind=label` payloads;
an envelope's kind is only counted.
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from typing import Any

FIELDS = ("in", "out", "late", "dupes_dropped", "jumps", "alerts", "quarantined")


class Tally:
    def __init__(self, mode: str, every_s: float, clock: Callable[[], float] = time.monotonic,
                 write: Callable[[str], None] | None = None):
        self.mode = mode
        self.every_s = float(every_s)
        self.clock = clock
        self.write = write or (lambda line: print(line, file=sys.stderr, flush=True))
        self.counts: Counter[str] = Counter()
        self.dupes: dict[str, int] = {}
        self.extra: Counter[str] = Counter()
        self.started = self.last = clock()

    def took(self, n: int = 1) -> None:
        self.counts["in"] += n

    def add(self, key: str, n: int = 1) -> None:
        """A role-specific count (the relay's posted and refused envelopes)."""
        self.extra[key] += n

    def gave(self, obj: Any) -> None:
        self.counts["out"] += 1
        if not isinstance(obj, dict):
            return
        kind = obj.get("kind")
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
        if kind == "record":
            self.counts["late"] += payload.get("order") == "late"
            self.counts["jumps"] += payload.get("quality") == "jump"
        elif kind == "event":
            self.counts["alerts"] += 1
        elif kind == "quarantine":
            self.counts["quarantined"] += 1
        elif kind == "health" and isinstance(payload.get("duplicates"), int):
            self.dupes[str(obj.get("device_id"))] = payload["duplicates"]

    def line(self) -> str:
        counts = {**self.counts, "dupes_dropped": sum(self.dupes.values())}
        parts = [f"{key}={counts.get(key, 0)}" for key in FIELDS] + [f"{k}={v}" for k, v in sorted(self.extra.items())]
        return f"kalis: MODE={self.mode} t={int(self.clock() - self.started)}s " + " ".join(parts)

    def tick(self, force: bool = False) -> None:
        if self.every_s <= 0 and not force:
            return
        now = self.clock()
        if force or now - self.last >= self.every_s:
            self.write(self.line())
            self.last = now

    def counted_in(self, lines: Iterable[str]) -> Iterator[str]:
        for line in lines:
            self.took()
            yield line

    def counted_out(self, objs: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
        for obj in objs:
            self.gave(obj)
            self.tick()
            yield obj
