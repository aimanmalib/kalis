"""Geofence engine by event time (PRD 4.5): votes, ENTER/EXIT, finality, retract on late data, silence, naive mode."""

from __future__ import annotations

import random

from hypothesis import given, settings
from hypothesis import strategies as st

from kalis import config, stream
from kalis.geo import destination
from kalis.geofence import IN, NONE, OUT, GeofenceEngine, load_sites
from kalis.pipeline import KalisPipeline
from kalis.schema import envelope

T0 = 1_800_000_000_000
CANON = stream.canonical_map(config.load_json("kit-map.json"))
# Fixture sites (not the owner's config): a 100 m circle 1112 m north of the track start, and a square well off the track.
SITES = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "properties": {"id": "cust-a", "class": "customer", "radius_m": 100},
     "geometry": {"type": "Point", "coordinates": [77.59, 12.98]}},
    {"type": "Feature", "properties": {"id": "depot-b", "class": "depot"},
     "geometry": {"type": "Polygon", "coordinates": [[[77.60, 12.97], [77.601, 12.97], [77.601, 12.971],
                                                      [77.60, 12.971], [77.60, 12.97]]]}},
]}
# Northbound at 10 m per second: inside the circle for points 102..121, beyond its 20 m buffer before 100 and after 123.
ENTER_AT, EXIT_AT = 102, 124


def _cfg(**over) -> dict:
    return {**config.settings(), **over}


def _rec(i: int, dev: str = "truck-01", speed: float = 36.0) -> dict:
    lat, lon = destination(12.97, 77.59, 0.0, 10.0 * i)
    return {"device_id": dev, "ts_event": T0 + i * 1000, "lat": round(lat, 6), "lon": round(lon, 6),
            "speed_kmh": speed, "heading": 0.0, "seq": i, "ignition": True}


def _engine(event_time: bool = True, **over) -> GeofenceEngine:
    return GeofenceEngine(_cfg(**over), load_sites(SITES), "kalis" if event_time else "naive", event_time)


def _feed(eng: GeofenceEngine, recs) -> list[dict]:
    out = []
    for r in recs:
        out.extend(eng.add(r, r["ts_event"]))
    return out


def _live(out: list[dict]) -> set[tuple[str, str, int]]:
    """Events still standing after retracts: (site, type, ts_event)."""
    alive: dict[str, tuple[str, str, int]] = {}
    for e in out:
        p = e["payload"]
        if p["status"] == "retract":
            alive.pop(p["id"], None)
        else:
            alive[p["id"]] = (p["site_id"], p["type"], p["ts_event"])
    return set(alive.values())


def test_votes_have_a_buffer_ring_with_no_vote():
    eng = _engine()
    assert eng.vote(*destination(12.98, 77.59, 90.0, 50.0))[0] == IN
    assert eng.vote(*destination(12.98, 77.59, 90.0, 110.0))[0] == NONE  # 10 m beyond the edge, inside the buffer
    assert eng.vote(*destination(12.98, 77.59, 90.0, 130.0))[0] == OUT
    assert eng.vote(12.9705, 77.6005)[1] == IN  # polygon
    assert eng.vote(12.9705, 77.6015)[1] == OUT


def test_drive_through_gives_enter_then_exit_at_the_first_point_of_each_run():
    eng = _engine()
    out = _feed(eng, [_rec(i) for i in range(200)])
    got = [(e["payload"]["type"], e["payload"]["status"], e["payload"]["ts_event"]) for e in out]
    assert got == [("ENTER", "provisional", T0 + ENTER_AT * 1000), ("EXIT", "provisional", T0 + EXIT_AT * 1000)]
    assert all(e["kind"] == "event" and e["pipeline"] == "kalis" and e["payload"]["site_id"] == "cust-a" for e in out)


def test_events_become_final_only_after_the_watermark_passes_by_finality():
    eng = _engine()
    _feed(eng, [_rec(i) for i in range(200)])
    enter_ts = T0 + ENTER_AT * 1000
    assert eng.finalize("truck-01", enter_ts + 119_000, False, 0) == []
    fin = eng.finalize("truck-01", enter_ts + 120_000, False, 0)
    assert [(e["payload"]["type"], e["payload"]["status"]) for e in fin] == [("ENTER", "final")]
    assert eng.finalize("truck-01", T0 + 10**9, True, 0) == []  # silent: the EXIT waits
    assert [e["payload"]["type"] for e in eng.flush(0)] == ["EXIT"]


def test_late_burst_retracts_the_provisional_enter_and_issues_the_right_one():
    eng = _engine()
    hidden = set(range(ENTER_AT, ENTER_AT + 6))  # the first six points inside arrive late
    first = _feed(eng, [_rec(i) for i in range(115) if i not in hidden])
    assert [(e["payload"]["status"], e["payload"]["ts_event"]) for e in first] == [
        ("provisional", T0 + (ENTER_AT + 6) * 1000)]
    wrong_id = first[0]["payload"]["id"]
    late = _feed(eng, [_rec(i) for i in sorted(hidden)])
    got = [(e["payload"]["status"], e["payload"]["id"] if e["payload"]["status"] == "retract" else e["payload"]["ts_event"])
           for e in late]
    assert ("retract", wrong_id) in got and ("provisional", T0 + ENTER_AT * 1000) in got and len(got) == 2
    assert eng.counts["retract"] == 1


def test_jump_records_are_never_used():
    eng = _engine()
    inside = _rec(110)
    recs = [_rec(i) for i in range(50)] + [{**inside, "ts_event": T0 + (50 + k) * 1000, "quality": "jump"} for k in range(3)]
    assert _feed(eng, recs) == []


@settings(max_examples=40, deadline=None)
@given(st.integers(0, 10_000), st.integers(1, 40))
def test_final_events_do_not_depend_on_arrival_order(seed, window):
    """Within the kept history, any arrival order ends with the events of the event-time order."""
    recs = [_rec(i) for i in range(60, 160)]
    rng = random.Random(seed)
    shuffled = []
    for k in range(0, len(recs), window):
        chunk = recs[k:k + window]
        rng.shuffle(chunk)
        shuffled.extend(chunk)
    ref = _live(_feed(_engine(), recs))
    assert _live(_feed(_engine(), shuffled)) == ref
    assert ref == {("cust-a", "ENTER", T0 + ENTER_AT * 1000), ("cust-a", "EXIT", T0 + EXIT_AT * 1000)}


def test_naive_mode_decides_on_arrival_final_at_once_and_never_retracts():
    recs = [_rec(i) for i in range(60, 160)]
    swapped = recs[:]
    for k in range(0, len(swapped) - 6, 6):  # every six records, the last three come first
        swapped[k:k + 6] = swapped[k + 3:k + 6] + swapped[k:k + 3]
    naive = _feed(_engine(event_time=False), swapped)
    assert naive and all(e["payload"]["status"] == "final" and e["pipeline"] == "naive" for e in naive)
    kalis = _feed(_engine(), swapped)
    assert _live(kalis) == {("cust-a", "ENTER", T0 + ENTER_AT * 1000), ("cust-a", "EXIT", T0 + EXIT_AT * 1000)}
    assert {(e["payload"]["type"], e["payload"]["ts_event"]) for e in naive} != {
        ("ENTER", T0 + ENTER_AT * 1000), ("EXIT", T0 + EXIT_AT * 1000)}


def _env(rec: dict, arrival: int) -> dict:
    return envelope("record", "truth", rec["device_id"], rec["ts_event"], arrival, rec)


def test_pipeline_gives_no_exit_while_the_device_is_silent():
    """truck-01 stops reporting inside the customer while moving; truck-02 keeps the clock going for ten minutes."""
    pipe = KalisPipeline(_cfg(), CANON, SITES)
    out = []
    for i in range(112):
        out.extend(pipe.feed(_env(_rec(i), T0 + i * 1000)))
    for k in range(112, 712):
        out.extend(pipe.feed(_env(_rec(k, dev="truck-02"), T0 + k * 1000)))
    assert pipe.corrector.silent_since("truck-01") is not None
    mine = [e["payload"] for e in out if e["kind"] == "event" and e["device_id"] == "truck-01"]
    assert [p["type"] for p in mine] == ["ENTER"] and all(p["status"] == "provisional" for p in mine)


def test_pipeline_finalizes_with_the_corrector_watermark_and_flush():
    pipe = KalisPipeline(_cfg(), CANON, SITES)
    out = []
    for i in range(400):
        out.extend(pipe.feed(_env(_rec(i), T0 + i * 1000)))
    finals = [e["payload"] for e in out if e["kind"] == "event" and e["payload"]["status"] == "final"]
    assert [(p["type"], p["ts_event"]) for p in finals] == [("ENTER", T0 + ENTER_AT * 1000), ("EXIT", T0 + EXIT_AT * 1000)]
    assert [e for e in pipe.flush() if e["kind"] == "event"] == []


@settings(max_examples=200, deadline=None)
@given(st.floats(0, 360), st.floats(0, 400))
def test_box_shortcut_gives_the_same_vote_as_the_exact_distance(bearing, dist):
    eng = _engine()
    for site_i, (lat0, lon0) in ((0, (12.98, 77.59)), (1, (12.9705, 77.6005))):
        lat, lon = destination(lat0, lon0, bearing, dist)
        d = eng.sites[site_i].distance_m(lat, lon)
        exact = IN if d <= 0 else OUT if d > eng.buffer_m else NONE
        assert eng.vote(lat, lon)[site_i] == exact


def test_newest_first_backlog_is_announced_once_after_it_settles():
    """Dead zone over the customer: points 96..160 arrive late, newest first; the ENTER is announced once, at the right time."""
    pipe = KalisPipeline(_cfg(), CANON, SITES)
    out = []
    for i in range(96):
        out.extend(pipe.feed(_env(_rec(i), T0 + i * 1000)))
    back = T0 + 200_000
    for n, i in enumerate(range(160, 95, -1)):
        out.extend(pipe.feed(_env(_rec(i), back + n)))
    for k in range(161, 400):
        out.extend(pipe.feed(_env(_rec(k), T0 + 40_000 + k * 1000)))
    ev = [e["payload"] for e in out if e["kind"] == "event"]
    assert pipe.geofence.counts["retract"] == 0
    assert [(p["type"], p["status"], p["ts_event"]) for p in ev if p["type"] == "ENTER"] == [
        ("ENTER", "provisional", T0 + ENTER_AT * 1000), ("ENTER", "final", T0 + ENTER_AT * 1000)]
