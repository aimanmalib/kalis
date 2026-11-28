"""Trip engine (PRD 4.5) and clock skew correction (PRD 4.4), alone and through the Kalis pipeline. ADR 0005."""

from __future__ import annotations

import random

from hypothesis import given, settings
from hypothesis import strategies as st

from kalis.geo import destination, haversine_m
from kalis.pipeline import KalisPipeline
from kalis.skew import SkewEstimator
from kalis.trips import TripEngine
from tests.test_geofence import CANON, ENTER_AT, EXIT_AT, SITES, T0, _cfg, _env, _rec

DRIVE_FROM, DRIVE_TO = 10, 130  # seconds: still before, driving north at 10 m/s between, still after


def _track(n: int = 600, dev: str = "truck-01") -> list[dict]:
    """Still for 10 s, drive 120 s at 36 km/h, then still until n."""
    out = []
    for i in range(n):
        moved = min(max(i - DRIVE_FROM, 0), DRIVE_TO - DRIVE_FROM)
        lat, lon = destination(12.97, 77.59, 0.0, 10.0 * moved)
        speed = 36.0 if DRIVE_FROM <= i < DRIVE_TO else 0.0
        out.append({"device_id": dev, "ts_event": T0 + i * 1000, "lat": round(lat, 6), "lon": round(lon, 6),
                    "speed_kmh": speed, "heading": 0.0, "seq": i, "ignition": True})
    return out


def _trips(envs: list[dict], status: str = "final") -> list[dict]:
    return [e["payload"] for e in envs if e["kind"] == "trip" and e["payload"]["status"] == status]


def _distance(recs: list[dict], a: int, b: int) -> float:
    return sum(haversine_m(p["lat"], p["lon"], q["lat"], q["lon"]) for p, q in zip(recs[a:b], recs[a + 1:b + 1]))


def test_trip_starts_and_ends_at_the_first_point_of_each_run_with_the_haversine_distance():
    recs = _track()
    eng = TripEngine(_cfg(), "kalis")
    out = []
    for r in recs:
        out.extend(eng.add(r, 0))
    out.extend(eng.flush(0))
    (trip,) = _trips(out)
    assert (trip["ts_start"], trip["ts_end"]) == (T0 + DRIVE_FROM * 1000, T0 + DRIVE_TO * 1000)
    assert abs(trip["distance_m"] - _distance(recs, DRIVE_FROM, DRIVE_TO)) < 0.2
    assert abs(trip["distance_m"] - 1200) < 5


def test_short_runs_and_short_stops_do_not_make_or_split_trips():
    cfg = _cfg()
    recs = _track()
    for r in recs[60:65]:
        r["speed_kmh"] = 0.0  # a five-second stop mid-trip
    eng = TripEngine(cfg, "kalis")
    out = []
    for r in recs[:450] + [{**r, "ts_event": r["ts_event"] + 450_000, "speed_kmh": 20.0} for r in recs[:20]]:
        out.extend(eng.add(r, 0))  # the last 20 s are a run shorter than trip_start_s, then the input ends
    out.extend(eng.flush(0))
    assert [(t["ts_start"], t["ts_end"]) for t in _trips(out)] == [(T0 + DRIVE_FROM * 1000, T0 + DRIVE_TO * 1000)]


def test_trip_summary_is_final_only_after_the_stop_lasts_trip_end_s_plus_finality():
    cfg = _cfg()
    eng = TripEngine(cfg, "kalis")
    confirm = DRIVE_TO + cfg["trip_end_s"]
    for r in _track():
        out = eng.add(r, 0)
        i = (r["ts_event"] - T0) // 1000
        assert bool(_trips(out, "provisional")) == (i == confirm)
        out = eng.finalize("truck-01", r["ts_event"], False, 0)
        assert bool(_trips(out)) == (i == confirm + cfg["finality_s"])


def test_jump_points_do_not_add_distance():
    recs = _track()
    far = destination(recs[50]["lat"], recs[50]["lon"], 90.0, 2000.0)
    recs[50] = {**recs[50], "lat": far[0], "lon": far[1], "quality": "jump"}
    eng = TripEngine(_cfg(), "kalis")
    out = []
    for r in recs:
        out.extend(eng.add(r, 0))
    out.extend(eng.flush(0))
    (trip,) = _trips(out)
    assert abs(trip["distance_m"] - 1200) < 5


@settings(max_examples=25, deadline=None)
@given(st.integers(0, 2**32), st.integers(1, 60))
def test_final_trips_do_not_depend_on_arrival_order(seed, window):
    recs = _track(500)
    rng = random.Random(seed)
    shuffled = []
    for k in range(0, len(recs), window):
        chunk = recs[k:k + window]
        rng.shuffle(chunk)
        shuffled.extend(chunk)
    ref, eng = TripEngine(_cfg(), "kalis"), TripEngine(_cfg(), "kalis")
    a = [e for r in recs for e in ref.add(r, 0)] + ref.flush(0)
    b = [e for r in shuffled for e in eng.add(r, 0)] + eng.flush(0)
    assert _trips(a) == [t for t in _trips(b)]


def test_naive_trips_are_final_at_once_and_follow_arrival_order():
    recs = _track()
    eng = TripEngine(_cfg(), "naive", event_time=False)
    out = [e for r in recs[:DRIVE_FROM + 50] + recs[DRIVE_FROM + 60:] + recs[DRIVE_FROM + 50:DRIVE_FROM + 60]
           for e in eng.add(r, 0)]
    assert {t["status"] for t in (e["payload"] for e in out if e["kind"] == "trip")} == {"final"}
    assert eng.counts["retract"] == 0 and len(_trips(out)) == 1


# ---- clock skew ----

def _fleet(n: int, skew_s: dict[str, float], arrive_ms: int = 1000) -> list[dict]:
    """Four trucks on the geofence fixture track; each record arrives `arrive_ms` after its true time."""
    out = []
    for i in range(n):
        for d in range(1, 5):
            dev = f"truck-0{d}"
            rec = _rec(i, dev=dev)
            rec["ts_event"] += int(skew_s.get(dev, 0) * 1000)
            out.append(_env(rec, T0 + i * 1000 + arrive_ms))
    return out


def test_skewed_clock_is_found_and_its_events_come_out_at_true_time():
    pipe = KalisPipeline(_cfg(), CANON, SITES)
    out = [e for env in _fleet(400, {"truck-03": 90}) for e in pipe.feed(env)] + pipe.flush()
    recs = [e["payload"] for e in out if e["kind"] == "record" and e["device_id"] == "truck-03"]
    assert recs[-1]["skew_corrected"] and recs[-1]["skew_s"] == 90.0
    assert recs[-1]["ts_event"] == recs[-1]["ts_raw"] - 90_000
    assert not any(r["skew_corrected"] for e in out if e["kind"] == "record" and e["device_id"] != "truck-03"
                   for r in [e["payload"]])
    finals = [(e["payload"]["type"], e["payload"]["ts_event"]) for e in out
              if e["kind"] == "event" and e["device_id"] == "truck-03" and e["payload"]["status"] == "final"]
    assert finals == [("ENTER", T0 + ENTER_AT * 1000), ("EXIT", T0 + EXIT_AT * 1000)]
    health = [e["payload"] for e in out if e["kind"] == "health" and e["device_id"] == "truck-03"]
    assert health[-1]["skew_s"] == 90.0


def test_small_offsets_and_too_few_devices_are_left_alone():
    pipe = KalisPipeline(_cfg(), CANON, SITES)
    out = [e for env in _fleet(120, {"truck-03": 20}) for e in pipe.feed(env)]  # under skew_threshold_s
    assert not any(e["payload"].get("skew_corrected") for e in out if e["kind"] == "record")
    lone = KalisPipeline(_cfg(), CANON, SITES)
    out = [e for env in _fleet(120, {"truck-03": 90}) if env["device_id"] == "truck-03" for e in lone.feed(env)]
    assert not any(e["payload"].get("skew_corrected") for e in out if e["kind"] == "record")


def test_a_backlog_burst_is_not_a_stable_sample():
    est = SkewEstimator(_cfg())
    for i in range(10):
        est.observe("truck-01", T0 + i * 1000 + 500, T0 + i * 1000)
    live = len(est.offsets["truck-01"])
    for i in range(10, 200):  # a dead zone's backlog, all arriving within one second
        est.observe("truck-01", T0 + 400_000 + i, T0 + i * 1000)
    assert len(est.offsets["truck-01"]) == live


def test_points_released_before_the_skew_was_found_are_re_timed_too():
    """truck-03 starts parked inside the customer, then drives off; its first points leave the corrector at +90 s."""
    def parked_then_off(skew: float) -> list[dict]:
        envs = []
        for env in _fleet(300, {"truck-03": skew}):
            if env["device_id"] == "truck-03":
                i = env["payload"]["seq"]
                lat, lon = destination(12.97, 77.59, 0.0, 10.0 * (112 + max(0, i - 60)))
                env = {**env, "payload": {**env["payload"], "lat": round(lat, 6), "lon": round(lon, 6)}}
            envs.append(env)
        return envs

    def finals(envs: list[dict]) -> list[tuple]:
        pipe = KalisPipeline(_cfg(), CANON, SITES)
        out = [e for env in envs for e in pipe.feed(env)] + pipe.flush()
        return [(p["type"], p["ts_event"]) for e in out if e["kind"] == "event" and e["device_id"] == "truck-03"
                for p in [e["payload"]] if p["status"] == "final"]

    reference = finals(parked_then_off(0))
    assert reference and reference[0] == ("ENTER", T0)
    assert finals(parked_then_off(90)) == reference
