"""Live scoreboard (ADR 0020): a run still going scores missed alerts only past the finality horizon, for both pipelines.

Fixture = the repo's own seed-1 run cut at minute 42 of arrival without flushing the pipelines, which is what the live
dashboard sees mid-run. Before ADR 0020 Kalis showed every event younger than its confirmation time as missed.
"""

from functools import lru_cache

import pytest

from kalis import config, stream
from kalis.generator import generate, load_routes
from kalis.inject import inject, pick_dead_zones
from kalis.naive import NaivePipeline
from kalis.pipeline import KalisPipeline
from kalis.web.state import LiveState

CUT_MIN = 42


@lru_cache(maxsize=1)
def _run_cut() -> dict[str, list[dict]]:
    sc, cfg, sites = config.load_json("scenario.json"), config.settings(), config.load_json("geofences.geojson")
    canon = stream.canonical_map(config.load_json("kit-map.json"))
    envs = list(inject(generate(1, sc, load_routes()), 1, sc, pick_dead_zones(1, sc, load_routes())))
    start = min(e["ts_emit"] for e in envs)
    envs = [e for e in envs if e["ts_emit"] < start + CUT_MIN * 60_000]
    out = {"truth": [e for e in envs if e["kind"] in ("truth", "label")]}
    recs = [e for e in envs if e["kind"] == "record"]
    for name, pipe in (("naive", NaivePipeline(cfg, canon, sites)), ("kalis", KalisPipeline(cfg, canon, sites))):
        out[name] = [o for e in recs for o in pipe.feed(e)]
    return out


def _metrics(web_over: dict | None = None, lost: tuple[int, int] | None = None) -> dict:
    web = {**config.load_json("web.json"), **(web_over or {})}
    st = LiveState(web, config.settings(), config.load_json("geofences.geojson"), clock=lambda: 0)
    run = _run_cut()
    start = min(e["ts_emit"] for e in run["truth"])
    for s in ("truth", "naive", "kalis"):
        envs = run[s]
        if lost:  # posts lost while the dashboard was down: both pipelines miss the same arrival minutes
            envs = [e for e in envs if s == "truth" or not lost[0] <= (e["ts_emit"] - start) // 60_000 < lost[1]]
        st.add(s, envs)
    return st.metrics(force=True)


def test_missed_counts_only_past_the_horizon_for_both_pipelines():
    m = _metrics()
    assert (m["naive"]["fn"], m["kalis"]["fn"]) == (9, 0)  # PRAHANTAR appendix D, minute 42, seed 1
    assert (m["naive"]["fp"], m["kalis"]["fp"]) == (91, 6)
    assert m["kalis"]["awaiting"] > 0  # the young events are shown apart, not hidden
    assert m["kalis"]["exit_in_silence"] < m["naive"]["exit_in_silence"]


def test_horizon_zero_brings_back_the_young_events_as_missed():
    m = _metrics({"final_horizon_s": 0})
    assert m["kalis"]["fn"] > 0 and m["kalis"]["awaiting"] == 0


def test_horizon_is_past_kalis_confirmation_after_the_longest_outage():
    """An event inside an outage reaches Kalis only when the outage ends and the burst is released; Kalis then waits
    for the watermark and `finality_s`. A shorter horizon showed Kalis 'missed' on the live board mid-outage."""
    web, cfg, sc = config.load_json("web.json"), config.settings(), config.load_json("scenario.json")
    latest = (max(sc["outage_s"]) + max(sc["release_delay_s"]) + sc["jitter_s"]
              + cfg["finality_s"] + cfg["allowed_lateness_s"])
    assert web["final_horizon_s"] >= max(latest, cfg["finality_s"] + cfg["silence_s"])


def _record(dev: str, arrival: int, emit: int) -> dict:
    return {"kind": "record", "device_id": dev, "ts_event": arrival, "ts_emit": emit,
            "payload": {"lat": 3.1, "lon": 101.6, "speed_kmh": 30, "ts_ingest": arrival}}


def test_a_post_outage_burst_does_not_drag_the_median_hold_to_zero():
    st = LiveState(config.load_json("web.json"), config.settings(), config.load_json("geofences.geojson"),
                   clock=lambda: 0)
    held = [_record("truck-01", t, t + 15_000) for t in range(0, 100_000, 1000)]
    burst = [_record("truck-02", 200_000, 200_000) for _ in range(400)]  # released at arrival: behind the watermark
    st.add("kalis", held + burst)
    assert st._path(0)["hold_s"]["kalis"] == 15.0


def test_a_dashboard_gap_ages_out_of_the_rolling_window():
    gap = (5, 10)
    whole = _metrics({"score_window_min": 10_000}, lost=gap)
    assert whole["kalis"]["fn"] > 0  # without a window the lost minutes stay "missed" for good
    rolled = _metrics({"score_window_min": 20}, lost=gap)
    assert rolled["kalis"]["fn"] == 0
    assert rolled["kalis"]["ref_events"] < whole["kalis"]["ref_events"]


def _feed(st: LiveState, run: dict[str, list[dict]], lo: int, hi: int) -> None:
    for s in ("truth", "naive", "kalis"):
        st.add(s, [e for e in run[s] if lo <= e["ts_emit"] < hi])


@pytest.mark.parametrize("warm_s", [1, 0])
def test_a_dashboard_restart_mid_run_invents_no_missed_alerts(tmp_path, warm_s):
    """The reference engines live in the dashboard process and start empty after a restart, while the pipelines keep
    running. Before ADR 0034 their first record per truck fired ENTER for every truck parked in a site, and the
    scoreboard counted those as missed for both pipelines (seen live on 29 Nov after a deploy)."""
    web = {**config.load_json("web.json"), "ref_warm_s": warm_s}
    cfg, sites = config.settings(), config.load_json("geofences.geojson")
    run = _run_cut()
    start = min(e["ts_emit"] for e in run["truth"])
    cut, end = start + 21 * 60_000, start + CUT_MIN * 60_000 + 1

    one = LiveState(web, cfg, sites, clock=lambda: 0)
    _feed(one, run, start, end)
    base = one.metrics(force=True)

    before = LiveState(web, cfg, sites, clock=lambda: 0)
    _feed(before, run, start, cut)
    before.save(tmp_path)
    after = LiveState(web, cfg, sites, clock=lambda: 0)  # a new process: the reference engines start empty
    assert after.load(tmp_path)
    _feed(after, run, cut, end)
    got = after.metrics(force=True)

    if warm_s == 0:  # sabotage: without the rule the restart counts parked trucks as missed for both pipelines
        assert got["kalis"]["fn"] > base["kalis"]["fn"] and got["naive"]["fn"] > base["naive"]["fn"]
        return
    for pipe in ("kalis", "naive"):
        assert got[pipe]["fn"] == base[pipe]["fn"], pipe
        assert got[pipe]["fp"] == base[pipe]["fp"], pipe
