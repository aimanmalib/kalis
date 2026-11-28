"""Live run over Kafka (Jalan A, ADR 0011): the backup generator's records moved to the current minute and sent in real time.

Offline runs and tests keep the scenario's fixed start (byte-for-byte deterministic). A live run (`KALIS_LIVE=1`) shifts every
`ts_event` by the same amount so the first record lands on the current minute, waits `start_delay_s` so consumers that start at
the newest offset are already listening, then releases each record when its moment comes, at `pace_x` times real time.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Any


def enabled(env: Mapping[str, str] | None = None) -> bool:
    return (env if env is not None else os.environ).get("KALIS_LIVE", "").strip() == "1"


def paced(records: Iterable[dict[str, Any]], live_cfg: dict[str, Any],
          clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> Iterator[dict[str, Any]]:
    """Records in event-time order -> the same records, shifted to now and released at their (scaled) wall-clock moment."""
    pace = float(live_cfg["pace_x"])
    if pace <= 0:
        raise ValueError("live.pace_x must be above 0")
    sleep(float(live_cfg["start_delay_s"]))
    start_wall = clock()
    start_ms = int(start_wall // 60 * 60 * 1000)  # the current minute: easy to read on the dashboard
    first: int | None = None
    for rec in records:
        if first is None:
            first = rec["ts_event"]
        offset_s = (rec["ts_event"] - first) / 1000.0 / pace
        wait = start_wall + offset_s - clock()
        if wait > 0:
            sleep(wait)
        yield {**rec, "ts_event": start_ms + rec["ts_event"] - first}
