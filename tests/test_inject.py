"""Injector and backup generator (plan P1a): determinism, rates, and the shape of what comes out."""

from __future__ import annotations

import collections
import io
import json

import pytest

from kalis import config, stream
from kalis.generator import generate, load_routes
from kalis.geo import haversine_m
from kalis.inject import Injector, inject, pick_dead_zones

ROUTES = load_routes()


def _short(minutes: int = 12, vehicles: int = 6) -> dict:
    sc = config.load_json("scenario.json")
    sc["minutes"], sc["vehicles"] = minutes, vehicles
    return sc


def _bytes(seed: int, sc: dict) -> bytes:
    out = io.StringIO()
    stream.write_all(inject(generate(seed, sc, ROUTES), seed, sc, pick_dead_zones(seed, sc, ROUTES)), out)
    return out.getvalue().encode()


def test_same_seed_same_bytes_and_other_seed_differs():
    sc = _short()
    first = _bytes(1, sc)
    assert first == _bytes(1, sc)
    assert first != _bytes(2, sc)


def test_generator_is_ordered_complete_and_on_the_ground():
    sc = _short(minutes=3, vehicles=20)
    recs = list(generate(1, sc, ROUTES))
    assert len(recs) == 20 * 3 * 60
    assert [r["ts_event"] for r in recs] == sorted(r["ts_event"] for r in recs)
    for prev, cur in zip(recs, recs[20:]):
        assert prev["device_id"] == cur["device_id"]
        assert cur["ts_event"] - prev["ts_event"] == 1000
        # a truck at 1 Hz never moves further than motorway speed allows in one second
        assert haversine_m(prev["lat"], prev["lon"], cur["lat"], cur["lon"]) < 120 / 3.6 + 1
    assert all(12.7 < r["lat"] < 13.2 and 77.4 < r["lon"] < 77.9 for r in recs)


def test_device_output_does_not_depend_on_other_devices():
    sc = _short()
    recs = list(generate(3, sc, ROUTES))
    zones = pick_dead_zones(3, sc, ROUTES)

    def mine(feed):
        got = [e for e in inject(feed, 3, sc, zones) if e["device_id"] == "truck-03" and e["kind"] != "truth"]
        return sorted(json.dumps(e, sort_keys=True) for e in got)

    assert mine(recs) == mine([r for r in recs if r["device_id"] == "truck-03"])


def test_every_clean_record_arrives_and_truth_is_untouched():
    sc = _short()
    recs = list(generate(1, sc, ROUTES))
    out = list(inject(recs, 1, sc, pick_dead_zones(1, sc, ROUTES)))
    truth = [e["payload"] for e in out if e["kind"] == "truth"]
    assert truth == recs
    labels = [e["payload"] for e in out if e["kind"] == "label"]
    firsts = {(lb["device_id"], lb["seq"]) for lb in labels if lb["copy"] == 0}
    assert firsts == {(r["device_id"], r["seq"]) for r in recs}
    records = [e for e in out if e["kind"] == "record"]
    assert len(records) == len(labels) == len(recs) + sum(1 for lb in labels if "dup" in lb["kinds"])
    arrivals = [e["ts_emit"] for e in records]
    assert arrivals == sorted(arrivals)


def test_clock_skew_and_drift_move_reported_time_only():
    sc = _short(minutes=5, vehicles=8)
    out = list(inject(generate(1, sc, ROUTES), 1, sc, []))
    by_dev = collections.defaultdict(list)
    for e in out:
        if e["kind"] == "label" and e["payload"]["copy"] == 0:
            by_dev[e["device_id"]].append(e["payload"])
    reported = {(e["device_id"], e["payload"]["seq"]): e["ts_event"] for e in out if e["kind"] == "record"}
    for lb in by_dev["truck-03"]:
        assert reported[("truck-03", lb["seq"])] - lb["ts_true"] == 90_000
    last = max(by_dev["truck-07"], key=lambda lb: lb["ts_true"])
    assert reported[("truck-07", last["seq"])] - last["ts_true"] == pytest.approx(0.5 * 1000 * (5 * 60 - 1) / 60, abs=1)
    for lb in by_dev["truck-01"]:
        if "jump" not in lb["kinds"]:
            assert reported[("truck-01", lb["seq"])] == lb["ts_true"]


def test_dead_zone_backlog_is_released_after_coverage_returns():
    sc = _short(minutes=8, vehicles=1)
    first = next(generate(1, sc, ROUTES))
    zone = {"lat": first["lat"], "lon": first["lon"], "radius_m": 300.0, "route": "test"}
    sc.update(random_outage_per_hour=0, dup_p=0, jump_p=0)
    out = list(inject(generate(1, sc, ROUTES), 1, sc, [zone]))
    held = [e["payload"] for e in out if e["kind"] == "label" and "dead_zone" in e["payload"]["kinds"]]
    assert held, "the truck starts inside the zone, so its first records must be held"
    exit_ts = max(lb["ts_true"] for lb in held) + 1000
    arrivals = {lb["arrival"] for lb in held}
    assert len(arrivals) == 1
    assert exit_ts <= arrivals.pop() <= exit_ts + sc["release_delay_s"][1] * 1000


def test_seed_one_rates_within_twenty_percent_of_the_scenario():
    sc = config.load_json("scenario.json")
    inj = Injector(1, sc, pick_dead_zones(1, sc, ROUTES))
    labels = []
    clean = 0
    for rec in generate(1, sc, ROUTES):
        clean += 1
        labels += [e["payload"] for e in inj.feed(rec) if e["kind"] == "label"]
    labels += [e["payload"] for e in inj.flush() if e["kind"] == "label"]
    count = collections.Counter(k for lb in labels for k in lb["kinds"])
    assert count["dup"] / clean == pytest.approx(sc["dup_p"], rel=0.2)
    assert count["jump_start"] / clean == pytest.approx(sc["jump_p"], rel=0.2)
    outages = sum(d.scenario_outages for d in inj.devices.values())
    expected = sc["random_outage_per_hour"] * sc["vehicles"] * sc["minutes"] / 60
    assert outages == pytest.approx(expected, rel=0.2)
    bursts = {(lb["device_id"], lb["arrival"], k) for lb in labels for k in lb["kinds"] if k.startswith("burst_")}
    oldest = sum(1 for b in bursts if b[2] == "burst_oldest_first") / len(bursts)
    assert oldest == pytest.approx(sc["burst_order"]["oldest_first"], rel=0.2)
    assert count["dead_zone"] > 0
    jitter = [lb["arrival"] - lb["ts_true"] for lb in labels
              if lb["copy"] == 0 and not any(k in lb["kinds"] for k in ("dead_zone", "outage"))]
    assert 0 <= min(jitter) and max(jitter) <= sc["jitter_s"] * 1000


def test_bad_input_lines_become_quarantine_and_kit_shape_is_mapped():
    kit_map = config.load_json("kit-map.json")
    lines = ["not json", '{"device_id":"truck-01","ts_event":1795833000000,"lat":13.0,"lon":77.5}',
             '{"vehicleId":"20101093","timestamp":1795833000,"location":{"lat":13.0,"lon":77.6},"ignition":"on"}', ""]
    got = list(stream.decode(lines, kit_map))
    assert got[0]["kind"] == "quarantine" and got[0]["payload"]["reason"] == "not_json"
    assert got[1]["device_id"] == "truck-01" and got[2]["device_id"] == "20101093"
    assert got[2]["ts_event"] == 1795833000000 and got[2]["ignition"] is True
    assert len(got) == 3


def test_geofences_file_has_the_planned_sites():
    data = config.load_json("geofences.geojson")
    classes = collections.Counter(f["properties"]["class"] for f in data["features"])
    assert classes == {"depot": 2, "customer": 6, "restricted": 1}
    ids = [f["properties"]["id"] for f in data["features"]]
    assert len(ids) == len(set(ids))
    for f in data["features"]:
        if f["geometry"]["type"] == "Point":
            assert f["properties"]["radius_m"] > 0
    plan = config.load_json("routes/plan.json")
    assert len(plan["routes"]) <= plan["max_requests"]
    for stops in plan["routes"].values():
        assert set(stops) <= set(ids)
    assert [r["properties"]["id"] for r in ROUTES] == sorted(plan["routes"])


def test_inject_mode_reads_lines_and_writes_envelopes(monkeypatch, capsys):
    sc = _short(minutes=1, vehicles=2)
    lines = "".join(stream.encode(r) + "\n" for r in generate(1, sc, ROUTES)) + "garbage\n"
    real = config.load_json
    monkeypatch.setattr(config, "load_json", lambda name: sc if name == "scenario.json" else real(name))
    monkeypatch.setattr("sys.stdin", io.StringIO(lines))
    monkeypatch.setenv("SEED", "1")
    assert stream.run_inject() == 0
    kinds = collections.Counter(json.loads(x)["kind"] for x in capsys.readouterr().out.splitlines())
    assert kinds["truth"] == 2 * 60 and kinds["quarantine"] == 1 and kinds["record"] == kinds["label"] >= 120
