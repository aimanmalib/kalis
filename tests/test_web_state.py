"""Dashboard state stays bounded on an endless run (ADR 0019): duplicate keys are an LRU, leaked duplicates still count."""

from kalis import config
from kalis.web.state import LiveState


def _state(dup_keys_max: int) -> LiveState:
    web = {**config.load_json("web.json"), "dup_keys_max": dup_keys_max}
    return LiveState(web, config.settings(), config.load_json("geofences.geojson"), clock=lambda: 0)


def _rec(seq: int, dev: str = "truck-01") -> dict:
    return {"kind": "record", "device_id": dev, "ts_emit": seq, "ts_event": seq,
            "payload": {"device_id": dev, "seq": seq, "ts_event": seq, "lat": 12.9, "lon": 77.6}}


def test_dup_keys_never_exceed_the_cap():
    st = _state(50)
    for pipe in ("kalis", "naive"):
        st.add(pipe, [_rec(i) for i in range(5000)])
        assert len(st.dup_keys[pipe]) == 50
    assert st.dups == {"kalis": 0, "naive": 0}


def test_recent_duplicates_still_counted_and_refreshed():
    st = _state(50)
    st.add("naive", [_rec(i) for i in range(100)])
    st.add("naive", [_rec(99), _rec(60)])  # both inside the last 50 keys
    assert st.dups["naive"] == 2
    st.add("naive", [_rec(i) for i in range(100, 149)])  # 49 new keys: 60 was refreshed, so it survives
    st.add("naive", [_rec(60), _rec(10)])  # 10 left the LRU long ago and is not counted
    assert st.dups["naive"] == 3
    assert st.dups["kalis"] == 0


def test_live_cap_covers_longest_outage_and_duplicate_delay():
    web, sc = config.load_json("web.json"), config.load_json("scenario.json")
    gap_s = max(sc["outage_s"]) + max(sc["release_delay_s"]) + max(sc["dup_delay_s"])
    assert web["dup_keys_max"] >= sc["vehicles"] * sc["hz"] * gap_s
