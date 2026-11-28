"""Clock skew estimate per device (PRD 4.4, ADR 0005).

A record is *stable* when, against the record that arrived `skew_stable_span` arrivals earlier on the same device, the time
between arrivals and the time between event stamps differ by less than `skew_stable_s` (a backlog burst arrives all at once,
so its records are not stable). The offset of a stable record is arrival minus raw event time; each device keeps the last
`skew_min_records` of them. The fleet baseline is the median of the device medians (at least `skew_min_devices` devices with a
full window). A device whose median is more than `skew_threshold_s` from the baseline is skewed: its clock is ahead by
baseline minus median. The applied correction follows the estimate in steps of `skew_step_s`, so a drifting clock does not
re-time the device on every record.
"""

from __future__ import annotations

from collections import deque
from statistics import median
from typing import Any


class SkewEstimator:
    def __init__(self, cfg: dict[str, Any]):
        self.threshold_ms = cfg["skew_threshold_s"] * 1000
        self.window = int(cfg["skew_min_records"])
        self.span = int(cfg["skew_stable_span"])
        self.stable_ms = cfg["skew_stable_s"] * 1000
        self.min_devices = int(cfg["skew_min_devices"])
        self.step_ms = cfg["skew_step_s"] * 1000
        self.recent: dict[str, deque[tuple[int, int]]] = {}
        self.offsets: dict[str, deque[int]] = {}
        self.medians: dict[str, float] = {}

    def observe(self, device_id: str, arrival: int, ts_raw: int) -> None:
        recent = self.recent.setdefault(device_id, deque(maxlen=self.span))
        if len(recent) == self.span:
            arr0, ts0 = recent[0]
            if ts_raw > ts0 and abs((arrival - arr0) - (ts_raw - ts0)) < self.stable_ms:
                win = self.offsets.setdefault(device_id, deque(maxlen=self.window))
                win.append(arrival - ts_raw)
                if len(win) == self.window:
                    self.medians[device_id] = median(win)
        recent.append((arrival, ts_raw))

    def baseline(self) -> float | None:
        if len(self.medians) < self.min_devices:
            return None
        return median(self.medians.values())

    def estimate(self, device_id: str) -> float | None:
        """How far ahead the device clock runs (ms), or None while there is not enough to say."""
        mine, base = self.medians.get(device_id), self.baseline()
        return None if mine is None or base is None else base - mine

    def target(self, device_id: str, applied: int) -> int:
        """The correction to apply now (ms, subtracted from the raw event time), given the one applied so far."""
        est = self.estimate(device_id)
        if est is None:
            return applied
        if abs(est) <= self.threshold_ms:
            return 0
        if abs(est - applied) < self.step_ms:
            return applied
        return int(round(est / 100.0)) * 100
