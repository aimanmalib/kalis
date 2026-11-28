import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from kalis.adapter import adapt, get_path, with_ingest
from kalis.config import load_json
from kalis.schema import CANONICAL_FIELDS

KIT = {
    "fields": {
        "device_id": {"path": "dev"},
        "ts_event": {"path": "t", "unit": "ms"},
        "lat": {"path": "pos.0"},
        "lon": {"path": "pos.1"},
        "speed_kmh": {"path": "v", "scale": 3.6},
        "heading": {"path": "hdg"},
        "seq": {"path": "n"},
        "ignition": {"path": "ign"},
    },
    "ts_valid_range_ms": [946684800000, 4102444800000],
}
GOOD = {"dev": "truck-12", "t": 1764300000000, "pos": [12.97, 77.59], "v": 10, "hdg": 90, "n": 5, "ign": True}


def kit(**over):
    fields = {**KIT["fields"], **over}
    return {**KIT, "fields": fields}


def test_maps_all_fields_and_scales_speed():
    res = adapt(json.dumps(GOOD).encode(), KIT)
    assert res.ok and res.reason is None
    assert tuple(res.record) == CANONICAL_FIELDS
    assert res.record["device_id"] == "truck-12"
    assert res.record["ts_event"] == 1764300000000
    assert (res.record["lat"], res.record["lon"]) == (12.97, 77.59)
    assert res.record["speed_kmh"] == pytest.approx(36.0)
    assert res.record["seq"] == 5 and res.record["ignition"] is True


def test_optional_fields_absent_become_none():
    res = adapt({"dev": 7, "t": 1764300000000, "pos": [1.5, 2.5]}, KIT)
    assert res.ok
    assert res.record["device_id"] == "7"
    assert res.record["speed_kmh"] is None and res.record["seq"] is None and res.record["ignition"] is None


@pytest.mark.parametrize("unit,value", [("s", 1764300000), ("s", "1764300000.0"), ("us", 1764300000000000),
                                        ("iso", "2025-11-28T03:20:00Z"), ("iso", "2025-11-28T11:20:00+08:00")])
def test_time_units(unit, value):
    res = adapt({**GOOD, "t": value}, kit(ts_event={"path": "t", "unit": unit}))
    assert res.ok and res.record["ts_event"] == 1764300000000


@pytest.mark.parametrize("msg,reason", [
    (b"{not json", "not_json"),
    (b"[1, 2]", "not_object"),
    ({**GOOD, "dev": ""}, "missing_device_id"),
    ({k: v for k, v in GOOD.items() if k != "dev"}, "missing_device_id"),
    ({k: v for k, v in GOOD.items() if k != "t"}, "missing_ts"),
    ({**GOOD, "t": "yesterday"}, "invalid_ts"),
    ({**GOOD, "t": 5}, "invalid_ts"),
    ({**GOOD, "t": True}, "invalid_ts"),
    ({**GOOD, "pos": []}, "missing_position"),
    ({**GOOD, "pos": [91, 10]}, "invalid_position"),
    ({**GOOD, "pos": ["x", 10]}, "invalid_position"),
    ({**GOOD, "pos": [0, 0]}, "null_island"),
])
def test_quarantine_reasons(msg, reason):
    res = adapt(msg, KIT)
    assert not res.ok and res.reason == reason


def test_iso_without_zone_is_rejected():
    res = adapt({**GOOD, "t": "2025-11-28T03:20:00"}, kit(ts_event={"path": "t", "unit": "iso"}))
    assert res.reason == "invalid_ts"


def test_every_reason_has_ui_text():
    reasons = {"not_json", "not_object", "missing_device_id", "missing_ts", "invalid_ts",
               "missing_position", "invalid_position", "null_island"}
    for lang in ("en", "ms"):
        text = load_json(f"i18n/{lang}.json")
        assert {f"quarantine.{r}" for r in reasons} <= set(text)


def test_bundled_kit_map_reads_its_own_shape():
    kit_map = load_json("kit-map.json")
    msg = {}
    for name, spec in kit_map["fields"].items():
        ts = 1764300000000 // {"ms": 1, "s": 1000}[kit_map["fields"]["ts_event"].get("unit", "ms")]
        value = {"device_id": "d1", "ts_event": ts, "lat": 12.9, "lon": 77.6}.get(name)
        if value is None:
            continue
        node = msg
        parts = spec["path"].split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = value
    assert adapt(msg, kit_map).ok


def test_get_path_and_ingest_metadata():
    assert get_path({"a": [{"b": 3}]}, "a.0.b") == 3
    assert get_path({"a": [1]}, "a.-1") == 1
    rec = with_ingest(adapt(GOOD, KIT).record, 1764300001000, {"topic": "t", "partition": 0, "offset": 9})
    assert rec["ts_ingest"] == 1764300001000 and rec["src"]["offset"] == 9


json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=True) | st.text(max_size=8),
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.sampled_from(["dev", "t", "pos", "v", "x"]), inner, max_size=5),
    max_leaves=12,
)


@settings(max_examples=300, deadline=None)
@given(json_values)
def test_never_raises_and_always_decides(value):
    res = adapt(value if isinstance(value, dict) else {"x": value}, KIT)
    assert res.ok != (res.reason is not None)
    if res.ok:
        assert -90 <= res.record["lat"] <= 90 and -180 <= res.record["lon"] <= 180


FIXTURE = Path(__file__).parent / "fixtures" / "kit-samples.jsonl"


def test_kit_map_is_measured_not_assumed():
    assert load_json("kit-map.json")["assumed"] is False


def test_kit_map_reads_ten_real_simulator_messages():
    lines = [line for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 10
    kit_map = load_json("kit-map.json")
    for line in lines:
        raw = json.loads(line)
        got = adapt(line, kit_map)
        assert got.ok, got.reason
        rec = got.record
        assert rec["device_id"] == str(raw["vehicleId"])
        assert rec["ts_event"] == raw["timestamp"] * 1000
        assert (rec["lat"], rec["lon"]) == (raw["location"]["lat"], raw["location"]["lon"])
        assert rec["speed_kmh"] == raw["speed"]
        assert rec["ignition"] is {"on": True, "off": False}[raw["ignition"]]


def test_ignition_words_come_from_the_map():
    spec = {**KIT, "fields": {**KIT["fields"], "ignition": {"path": "ign", "true": ["on"], "false": ["off"]}}}
    base = {k: v for k, v in GOOD.items() if k != "ign"}
    assert adapt({**base, "ign": "ON"}, spec).record["ignition"] is True
    assert adapt({**base, "ign": "off"}, spec).record["ignition"] is False
    assert adapt({**base, "ign": "maybe"}, spec).record["ignition"] is None
    assert adapt({**base, "ign": "on"}, KIT).record["ignition"] is None
