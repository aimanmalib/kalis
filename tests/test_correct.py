"""Corrector (MODE=correct, PRD 4.4 and 4.12): invariants, the truth/label ban, and each repair on its own."""

from __future__ import annotations

import io
import json

from hypothesis import given, settings
from hypothesis import strategies as st

from kalis import config, stream
from kalis.correct import Corrector
from kalis.generator import generate, load_routes
from kalis.geo import destination
from kalis.inject import inject, pick_dead_zones
from kalis.schema import envelope

T0 = 1_800_000_000_000
CANON = stream.canonical_map(config.load_json("kit-map.json"))


def _cfg(**over) -> dict:
    return {**config.settings(), **over}


def _rec(seq: int, lat: float = 12.97, lon: float = 77.59, ts: int | None = None, dev: str = "truck-01",
         speed: float = 36.0) -> dict:
    return {"device_id": dev, "ts_event": T0 + seq * 1000 if ts is None else ts, "lat": lat, "lon": lon,
            "speed_kmh": speed, "heading": 0.0, "seq": seq, "ignition": True}


def _track(n: int, dev: str = "truck-01") -> list[dict]:
    """A truck heading north at 36 km/h (10 m per second), one record per second."""
    out = []
    for i in range(n):
        lat, lon = destination(12.97, 77.59, 0.0, 10.0 * i)
        out.append(_rec(i, round(lat, 6), round(lon, 6), dev=dev))
    return out


def _env(rec: dict, arrival: int) -> dict:
    return envelope("record", "truth", rec["device_id"], rec["ts_event"], arrival, rec)


def _run(envs, cfg: dict | None = None) -> list[dict]:
    corr = Corrector(cfg or config.settings(), CANON)
    out = []
    for e in envs:
        out.extend(corr.feed(e))
    return out + corr.flush()


def _records(out: list[dict]) -> list[dict]:
    return [e["payload"] for e in out if e["kind"] == "record"]


def _last_health(out: list[dict], dev: str = "truck-01") -> dict:
    return [e for e in out if e["kind"] == "health" and e["device_id"] == dev][-1]["payload"]


def _short_injected(seed: int = 1) -> list[dict]:
    routes = load_routes()
    sc = config.load_json("scenario.json")
    sc["minutes"], sc["vehicles"] = 15, 6
    return list(inject(generate(seed, sc, routes), seed, sc, pick_dead_zones(seed, sc, routes)))


# ---- the ban: truth and label never reach the corrected stream (PRD 4.4) ----

def test_output_is_identical_with_or_without_truth_and_labels():
    mixed = _short_injected()
    only_records = [e for e in mixed if e["kind"] == "record"]
    assert len(only_records) < len(mixed)
    a, b = io.StringIO(), io.StringIO()
    stream.write_all(_run(mixed), a)
    stream.write_all(_run(only_records), b)
    assert a.getvalue() == b.getvalue()


def test_truth_and_label_payloads_are_not_even_read():
    class Explodes(dict):
        def __getitem__(self, key):
            raise AssertionError("payload of a non-record envelope was read")

        get = __getitem__

    poisoned = [{"kind": k, "device_id": "truck-01", "ts_emit": T0, "payload": Explodes()} for k in ("truth", "label")]
    assert _run(poisoned) == []


# ---- invariants over random arrival orders (PRD 4.12) ----

@settings(max_examples=60, deadline=None)
@given(n=st.integers(5, 80), data=st.data())
def test_invariants_hold_for_any_arrival_order(n, data):
    cfg = _cfg(history_min=1)  # one minute of history, so some records end up too_late
    track = _track(n)
    delays = data.draw(st.lists(st.integers(0, 120_000), min_size=n, max_size=n))
    dups = data.draw(st.lists(st.booleans(), min_size=n, max_size=n))
    arrivals = []
    for rec, d, dup in zip(track, delays, dups, strict=True):
        arrivals.append((rec["ts_event"] + d, rec))
        if dup:
            arrivals.append((rec["ts_event"] + d + 5_000, rec))
    arrivals.sort(key=lambda a: a[0])
    out = _run([_env(r, at) for at, r in arrivals], cfg)
    recs = _records(out)
    seqs = [r["seq"] for r in recs]
    assert len(seqs) == len(set(seqs)), "a truth record came out twice"
    in_order = [r["ts_event"] for r in recs if r["order"] == "in_order"]
    assert in_order == sorted(in_order) and len(in_order) == len(set(in_order))
    health = _last_health(out)
    assert len(seqs) + health["too_late"] == n, "every record is emitted or counted too_late"
    assert health["duplicates"] == sum(dups)
    assert all(r["quality"] == "ok" for r in recs), "a smooth track has no jumps"


# ---- each repair on its own ----

def test_duplicate_is_dropped_and_counted():
    rec = _rec(0)
    out = _run([_env(rec, T0), _env(rec, T0 + 3_000)])
    assert len(_records(out)) == 1
    assert _last_health(out)["duplicates"] == 1


def test_out_of_order_records_leave_sorted_once_the_watermark_passes():
    track = _track(40)
    order = list(reversed(track[:10])) + track[10:]
    out = _run([_env(r, T0 + 10_000 + i) for i, r in enumerate(order)])
    recs = _records(out)
    assert [r["seq"] for r in recs] == list(range(40))
    assert {r["order"] for r in recs} == {"in_order"}


def test_record_behind_the_released_stream_is_a_late_correction_and_too_old_is_too_late():
    track = _track(120)
    envs = [_env(r, r["ts_event"]) for r in track[1:]]
    envs.append(_env(track[0], track[-1]["ts_event"] + 1))  # 119 s late, inside 30 min of history
    out = _run(envs)
    late = [r for r in _records(out) if r["order"] == "late"]
    assert [r["seq"] for r in late] == [0]
    out = _run(envs, _cfg(history_min=1))  # only one minute of history: now too late
    assert 0 not in [r["seq"] for r in _records(out)]
    assert _last_health(out)["too_late"] == 1


def test_short_gps_jump_is_flagged_and_a_real_relocation_is_not():
    track = _track(30)
    for i in (10, 11):
        lat, lon = destination(track[i]["lat"], track[i]["lon"], 90.0, 2_000.0)
        track[i] = {**track[i], "lat": lat, "lon": lon}
    recs = _records(_run([_env(r, r["ts_event"]) for r in track]))
    assert [r["seq"] for r in recs if r["quality"] == "jump"] == [10, 11]
    moved = _track(30)
    for i in range(10, 30):  # stays 2 km east: more than jump_max_records, so it is accepted
        lat, lon = destination(moved[i]["lat"], moved[i]["lon"], 90.0, 2_000.0)
        moved[i] = {**moved[i], "lat": lat, "lon": lon}
    recs = _records(_run([_env(r, r["ts_event"]) for r in moved]))
    assert all(r["quality"] == "ok" for r in recs)


def test_moving_device_that_stops_sending_is_silent_since_its_last_point():
    track = _track(20)
    other = _track(200, dev="truck-02")
    envs = [_env(r, r["ts_event"]) for r in track] + [_env(r, r["ts_event"]) for r in other[20:]]
    corr = Corrector(config.settings(), CANON)
    out = [x for e in envs for x in corr.feed(e)]
    assert corr.silent_since("truck-01") == track[-1]["ts_event"]
    assert corr.silent_since("truck-02") is None
    silent = [e["payload"] for e in out if e["kind"] == "health" and e["device_id"] == "truck-01"][-1]
    assert silent["silent"] and silent["silent_for_s"] > 60
    released = [e["payload"]["seq"] for e in out if e["kind"] == "record" and e["device_id"] == "truck-01"]
    assert released == list(range(20)), "an idle device's buffer is released, not held until it returns"


def test_health_comes_every_ten_seconds_of_processing_time():
    track = _track(61)
    out = _run([_env(r, r["ts_event"]) for r in track])
    ticks = [e["ts_emit"] for e in out if e["kind"] == "health"]
    assert ticks[:6] == [T0 + k * 10_000 for k in range(1, 7)]


def test_bad_payload_is_quarantined_with_a_reason():
    bad = envelope("record", "truth", "truck-01", None, T0, {"device_id": "truck-01", "ts_event": T0})
    out = _run([bad])
    assert out[0]["kind"] == "quarantine" and out[0]["pipeline"] == "kalis" and out[0]["payload"]["reason"]


def test_mode_correct_reads_and_writes_json_lines(monkeypatch):
    lines = "".join(json.dumps(_env(r, r["ts_event"])) + "\n" for r in _track(5)) + "not json\n"
    monkeypatch.setattr("sys.stdin", io.StringIO(lines))
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    assert stream.run_correct() == 0
    kinds = [json.loads(x)["kind"] for x in out.getvalue().splitlines()]
    assert kinds.count("record") == 5
