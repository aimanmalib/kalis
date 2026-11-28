"""Live run that never ends (ADR 0018, PRAHANTAR 5a: the live generator exited after minute 120 and the map froze).

The first `minutes` of an endless run are the offline records; past them the generator keeps going, outages keep coming
and clock drift stops at `drift_max_s`.
"""

from __future__ import annotations

from itertools import islice

from kalis import config, live, stream
from kalis.generator import generate, load_routes, start_ms
from kalis.inject import Injector

ROUTES = load_routes()


def _sc(**over) -> dict:
    sc = config.load_json("scenario.json")
    sc.update(over)
    return sc


def test_endless_generator_starts_with_the_offline_records_and_goes_on():
    sc = _sc(minutes=2, vehicles=3)
    offline = list(generate(1, sc, ROUTES))
    endless = list(islice(generate(1, sc, ROUTES, endless=True), len(offline) + 3 * 60 * 10))
    assert endless[: len(offline)] == offline
    assert endless[-1]["ts_event"] - start_ms(sc) >= 11 * 60_000  # well past the scenario's 2 minutes
    assert all(a["ts_event"] <= b["ts_event"] for a, b in zip(endless, endless[1:]))


def _labels_past(sc: dict, minutes: int) -> tuple[list[dict], Injector]:
    inj = Injector(1, sc, [])
    labels = []
    for rec in islice(generate(1, sc, ROUTES, endless=True), minutes * 60 * sc["vehicles"]):
        labels += [e["payload"] for e in inj.feed(rec) if e["kind"] == "label"]
    return labels, inj


def test_outages_keep_coming_after_the_scenario_length():
    sc = _sc(minutes=2, vehicles=2, random_outage_per_hour=30, outage_s=[10, 20])
    labels, inj = _labels_past(sc, 30)
    horizon = start_ms(sc) + sc["minutes"] * 60_000
    late_outages = {p["device_id"] for p in labels if "outage" in p["kinds"] and p["ts_true"] > horizon + 10 * 60_000}
    assert late_outages == {"truck-01", "truck-02"}
    assert all(len(dev.outages) <= 3 for dev in inj.devices.values())  # windows already passed are dropped


def test_clock_drift_stops_at_its_cap():
    sc = _sc(minutes=1, vehicles=7, drift_s_per_min={"7": 30}, skew={}, random_outage_per_hour=0, dup_p=0, jump_p=0)
    cap_ms = sc["drift_max_s"] * 1000
    recs: list[dict] = []
    inj = Injector(1, sc, [])
    for rec in islice(generate(1, sc, ROUTES, endless=True), 6 * 60 * 7):
        recs += [e for e in inj.feed(rec) if e["kind"] == "record" and e["device_id"] == "truck-07"]
    truth = {r["seq"]: r["ts_event"] for r in generate(1, _sc(minutes=6, vehicles=7), ROUTES) if r["device_id"] == "truck-07"}
    drift = [e["payload"]["ts_event"] - truth[e["payload"]["seq"]] for e in recs]
    assert max(drift) == cap_ms and drift[-1] == cap_ms  # 30 s/min would be 180 s by minute 6 without the cap


def test_live_role_generator_does_not_stop_at_scenario_end(monkeypatch):
    monkeypatch.setenv("KALIS_LIVE", "1")
    monkeypatch.setattr(live, "paced", lambda records, _cfg: records)
    sc = config.load_json("scenario.json")
    n = sc["minutes"] * 60 * sc["vehicles"]
    beyond = next(islice(stream.role_generator(()), n + 5, None))
    assert beyond["seq"] == sc["minutes"] * 60
