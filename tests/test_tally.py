"""The 30 s count line each role prints for the Condense Logs tab (kalis/tally.py, ADR 0017)."""

from __future__ import annotations

from kalis import config, relay
from kalis.schema import envelope
from kalis.tally import FIELDS, Tally


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def rec(order: str = "in_order", quality: str = "ok") -> dict:
    return envelope("record", "kalis", "truck-01", 1000, 2000, {"order": order, "quality": quality})


def test_counts_come_from_what_the_role_wrote() -> None:
    clock, lines = Clock(), []
    tally = Tally("correct", 30, clock=clock, write=lines.append)
    list(tally.counted_in(["a", "b", "c", "d"]))
    out = [rec(), rec(order="late"), rec(quality="jump"), envelope("event", "kalis", "truck-01", 1, 2, {}),
           envelope("quarantine", "kalis", None, None, 2, {"reason": "not_json"}),
           envelope("health", "kalis", "truck-01", 1, 2, {"duplicates": 3}),
           envelope("health", "kalis", "truck-01", 1, 2, {"duplicates": 5}),  # cumulative: the latest wins
           envelope("health", "kalis", "truck-02", 1, 2, {"duplicates": 2})]
    assert list(tally.counted_out(out)) == out
    assert lines == []  # no line before the interval
    clock.t = 30.0
    tally.tick()
    assert lines == ["kalis: MODE=correct t=30s in=4 out=8 late=1 dupes_dropped=7 jumps=1 alerts=1 quarantined=1"]
    for field in FIELDS:
        assert f" {field}=" in lines[0]


def test_one_line_per_interval_and_a_last_line_at_exit() -> None:
    clock, lines = Clock(), []
    tally = Tally("inject", 30, clock=clock, write=lines.append)
    for t in (10, 29, 31, 45, 61, 62):
        clock.t = t
        tally.tick()
    assert len(lines) == 2
    tally.tick(force=True)
    assert len(lines) == 3


def test_zero_interval_prints_only_at_exit() -> None:
    lines: list[str] = []
    tally = Tally("generator", 0, clock=Clock(), write=lines.append)
    list(tally.counted_out([rec()] * 5))
    tally.tick()
    assert lines == []
    tally.tick(force=True)
    assert lines == ["kalis: MODE=generator t=0s in=0 out=5 late=0 dupes_dropped=0 jumps=0 alerts=0 quarantined=0"]


def test_truth_and_label_are_counted_by_kind_only() -> None:
    """The tally never opens a truth or label payload (PRD 4.4 spirit): a bogus payload changes nothing."""
    tally = Tally("inject", 0, clock=Clock(), write=lambda _l: None)
    tally.gave(envelope("truth", "truth", "truck-01", 1, 2, {"order": "late", "quality": "jump", "duplicates": 9}))
    tally.gave(envelope("label", "truth", "truck-01", 1, 2, {"order": "late", "duplicates": 9}))
    assert tally.line().endswith("in=0 out=2 late=0 dupes_dropped=0 jumps=0 alerts=0 quarantined=0")


def test_relay_counts_read_and_posted() -> None:
    cfg = config.settings()
    router = relay.Router(cfg, {})
    pre = cfg["kafka"]["team_prefix"]
    out_topic = f"{pre}{cfg['kafka']['topics']['out']}"
    msgs = [(out_topic, b'{"kind":"record","payload":{}}'), None, (out_topic, b'{"kind":"event","payload":{}}')]
    clock, lines = Clock(), []
    tally = Tally("relay", 30, clock=clock, write=lines.append)
    sent = relay.pump(msgs, router, lambda _s, _b: 200, cfg["kafka"]["relay"], clock=clock, sleep=lambda _s: None,
                      tally=tally)
    assert sent["kalis"] == 2
    tally.tick(force=True)
    assert lines[-1].startswith("kalis: MODE=relay t=0s in=2 out=2 ")
    assert lines[-1].endswith("posted_kalis=2")


def test_interval_lives_in_config() -> None:
    assert float(config.settings()["kafka"]["tally_s"]) > 0
