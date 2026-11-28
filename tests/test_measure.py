"""Naive pipeline and the measurer: fixtures only, never the owner's scenario numbers."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from kalis import config, measure, stream
from kalis.geo import destination
from kalis.naive import NaivePipeline
from kalis.pipeline import KalisPipeline
from kalis.schema import envelope

T0 = 1_800_000_000_000
CANON = stream.canonical_map(config.load_json("kit-map.json"))
SITES = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "properties": {"id": "cust-a", "class": "customer", "radius_m": 100},
     "geometry": {"type": "Point", "coordinates": [77.59, 12.98]}},
]}


def _cfg() -> dict:
    return config.settings()


def _rec(i: int, dev: str = "truck-01", shift_ms: int = 0) -> dict:
    lat, lon = destination(12.97, 77.59, 0.0, 10.0 * i)
    return {"device_id": dev, "ts_event": T0 + i * 1000 + shift_ms, "lat": round(lat, 6), "lon": round(lon, 6),
            "speed_kmh": 36.0, "heading": 0.0, "seq": i, "ignition": True}


def _send(recs: list[dict], arrival_step_ms: int = 1000) -> list[dict]:
    return [envelope("record", "truth", r["device_id"], r["ts_event"], T0 + k * arrival_step_ms, r)
            for k, r in enumerate(recs)]


def _run(pipe, envs: list[dict]) -> list[dict]:
    out = []
    for e in envs:
        out.extend(pipe.feed(e))
    return out + pipe.flush()


def _ref(recs: list[dict]) -> list[dict]:
    from kalis.geofence import load_sites
    return measure.reference(_cfg(), load_sites(SITES), recs)


# ---- naive pipeline ----

def test_naive_lets_duplicates_through_and_decides_final_at_once():
    recs = [_rec(i) for i in range(200)]
    envs = _send(recs)
    envs.insert(50, envs[49])  # one duplicate
    out = _run(NaivePipeline(_cfg(), CANON, SITES), envs)
    records = [e for e in out if e["kind"] == "record"]
    assert len(records) == 201 and all(e["pipeline"] == "naive" for e in out)
    events = [e["payload"] for e in out if e["kind"] == "event"]
    assert [(p["type"], p["status"]) for p in events] == [("ENTER", "final"), ("EXIT", "final")]
    assert measure.duplicates_leaked(records) == 1


def test_naive_alerts_on_a_gps_jump_where_kalis_filters_it():
    recs = [_rec(i) for i in range(90)]  # stays 400 m or more south of the site
    jumped = [dict(r, lat=12.98, lon=77.59) if i in (40, 41) else r for i, r in enumerate(recs)]
    for pipe, want_fp in ((NaivePipeline(_cfg(), CANON, SITES), 2), (KalisPipeline(_cfg(), CANON, SITES), 0)):
        raw = measure.score(_cfg(), _ref(recs), _run(pipe, _send(jumped)), [])
        assert (raw["ref_events"], raw["fp"]) == (0, want_fp), type(pipe).__name__


def test_naive_never_reads_truth_or_label():
    class Explodes(dict):
        def __getitem__(self, key):
            raise AssertionError("payload read")

        get = __getitem__

    poisoned = [{"kind": k, "device_id": "truck-01", "ts_emit": T0, "payload": Explodes()} for k in ("truth", "label")]
    assert _run(NaivePipeline(_cfg(), CANON, SITES), poisoned) == []


def test_mode_naive_reads_and_writes_json_lines(monkeypatch):
    lines = "\n".join(json.dumps(e) for e in _send([_rec(i) for i in range(200)])) + "\nnot json\n"
    monkeypatch.setattr(sys, "stdin", io.StringIO(lines))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    assert stream.run_naive() == 0
    kinds = [json.loads(x)["kind"] for x in out.getvalue().splitlines()]
    assert kinds.count("record") == 200 and kinds.count("event") == 2


# ---- measurer ----

def test_match_is_one_to_one_closest_first_within_tolerance():
    ref = [{"k": "a", "t": 100}, {"k": "a", "t": 130}, {"k": "b", "t": 100}]
    out = [{"k": "a", "t": 125}, {"k": "a", "t": 99}, {"k": "a", "t": 500}, {"k": "c", "t": 100}]
    pairs, fp, fn = measure.match(out, ref, lambda x: x["k"], "t", 30)
    assert sorted((o["t"], r["t"]) for o, r in pairs) == [(99, 100), (125, 130)]
    assert sorted(x["t"] for x in fp) == [100, 500] and fn == [ref[2]]


def test_score_counts_a_shifted_event_as_one_false_and_one_missed_alert():
    recs = [_rec(i) for i in range(300)]
    shifted = [_rec(i, shift_ms=60_000) for i in range(300)]  # every timestamp 60 s late, beyond the 30 s tolerance
    raw = measure.score(_cfg(), _ref(recs), _run(NaivePipeline(_cfg(), CANON, SITES), _send(shifted)), [])
    s = measure.summarise([raw])
    assert (raw["ref_events"], raw["fp"], raw["fn"]) == (2, 2, 2)
    assert s["fp_per_100"] == s["fn_per_100"] == 100.0 and s["median_err_s"] is None
    exact = measure.summarise([measure.score(_cfg(), _ref(recs), _run(NaivePipeline(_cfg(), CANON, SITES),
                                                                       _send(recs)), [])])
    assert (exact["fp"], exact["fn"], exact["median_err_s"], exact["lat_final_p50"]) == (0, 0, 0.0, 1.0)


def test_retracted_final_decision_no_longer_stands():
    def ev(status: str, i: str) -> dict:
        return {"kind": "event", "device_id": "d", "ts_emit": 1, "payload": {"id": i, "status": status}}
    envs = [ev("provisional", "x"), ev("final", "x"), ev("final", "y"), ev("retract", "x")]
    assert [e["id"] for e in measure.standing(envs, "event")] == ["y"]
    assert [e["id"] for e in measure.announced(envs, "event")] == ["x"]


def test_silent_spans_and_false_exits_inside_them():
    labels = [{"device_id": "d", "ts_true": t, "copy": 0, "kinds": ["dead_zone"]} for t in range(1000, 6000, 1000)]
    labels += [{"device_id": "d", "ts_true": 20_000, "copy": 0, "kinds": ["outage"]},
               {"device_id": "d", "ts_true": 3000, "copy": 1, "kinds": ["dead_zone", "dup"]},
               {"device_id": "d", "ts_true": 9000, "copy": 0, "kinds": ["jump"]}]
    assert measure.silent_spans(labels) == {"d": [(1000, 5000), (20_000, 20_000)]}


def test_percentile_is_nearest_rank():
    xs = [float(x) for x in range(1, 101)]
    assert (measure.percentile(xs, 50), measure.percentile(xs, 95), measure.percentile([], 50)) == (50.0, 95.0, None)


def test_run_seed_on_a_small_scenario_is_deterministic_and_scores_both_pipelines():
    from kalis.generator import load_routes
    sc = {**config.load_json("scenario.json"), "vehicles": 3, "minutes": 12}
    args = (sc, _cfg(), config.load_json("geofences.geojson"), load_routes(), CANON)
    a, b = measure.run_seed(2, *args), measure.run_seed(2, *args)
    assert a == b
    assert a["records"] >= a["truth"] - a["held"] and a["naive"]["dup_leaked"] == a["injected_dups"]
    assert a["kalis"]["dup_leaked"] == 0


def test_measure_tool_renders_every_pipeline_and_target(tmp_path: Path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import measure as tool  # tools/measure.py

    raw = measure.score(_cfg(), _ref([_rec(i) for i in range(300)]),
                        _run(NaivePipeline(_cfg(), CANON, SITES), _send([_rec(i) for i in range(300)])), [])
    run = {"seed": 9, "truth": 300, "records": 300, "held": 0, "injected_dups": 0, "naive": raw, "kalis": raw}
    text = tool.render([run], {"fp_per_100": 1, "dup_leaked": 0}, [9])
    assert "| 9 | 300 | 0 | 0 |" in text and tool.COMMAND in text and "## Targets missed" in text


def test_measured_md_names_the_current_config_hashes():
    """docs/MEASURED.md prints a sha256 prefix per config file; a stale prefix means the file was not regenerated."""
    import hashlib
    import re

    root = Path(__file__).resolve().parent.parent
    text = (root / "docs" / "MEASURED.md").read_text(encoding="utf-8")
    for name in ("scenario.json", "kalis.json"):
        got = re.search(rf"`config/{re.escape(name)}` \(sha256 `([0-9a-f]+)…`\)", text)
        assert got, name
        assert hashlib.sha256((root / "config" / name).read_bytes()).hexdigest().startswith(got.group(1)), name
