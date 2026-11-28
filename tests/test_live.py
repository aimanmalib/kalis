"""Live run pacing (ADR 0011): records move to the current minute and leave at their own moment; offline stays untouched."""

from kalis import live


class Clock:
    def __init__(self, t: float):
        self.t = t
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s


def _recs(n: int, step_ms: int = 1000, t0: int = 1_795_000_000_000):
    return [{"device_id": "truck-01", "ts_event": t0 + i * step_ms, "seq": i} for i in range(n)]


def test_shift_to_current_minute_and_real_time_pace():
    clk = Clock(1_800_000_123.4)
    out = list(live.paced(_recs(4), {"pace_x": 1.0, "start_delay_s": 30}, clk.now, clk.sleep))
    assert clk.slept[0] == 30  # consumers at the newest offset get time to join
    minute = int((1_800_000_123.4 + 30) // 60 * 60 * 1000)
    assert [r["ts_event"] for r in out] == [minute, minute + 1000, minute + 2000, minute + 3000]
    assert [r["seq"] for r in out] == [0, 1, 2, 3]
    assert abs(sum(clk.slept[1:]) - 3.0) < 1e-6  # three seconds of event time took three seconds


def test_faster_pace_and_no_wait_when_behind():
    clk = Clock(100.0)
    list(live.paced(_recs(5), {"pace_x": 2.0, "start_delay_s": 0}, clk.now, clk.sleep))
    assert abs(sum(clk.slept) - 2.0) < 1e-6
    same_tick = [{"device_id": d, "ts_event": 5000} for d in ("a", "b", "c")]
    clk2 = Clock(0.0)
    list(live.paced(same_tick, {"pace_x": 1.0, "start_delay_s": 0}, clk2.now, clk2.sleep))
    assert clk2.slept == [0.0]  # records of the same tick go out together


def test_enabled_only_with_flag():
    assert live.enabled({"KALIS_LIVE": "1"})
    assert not live.enabled({}) and not live.enabled({"KALIS_LIVE": "0"})


def test_offline_generator_is_unchanged(monkeypatch):
    from itertools import islice

    from kalis import stream
    monkeypatch.delenv("KALIS_LIVE", raising=False)
    first = next(islice(stream.role_generator(()), 1))
    assert first["seq"] == 0 and first["ts_event"] % 60000 == 0
