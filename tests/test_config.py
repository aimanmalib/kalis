import json

import pytest

from kalis import config
from kalis.__main__ import main
from kalis import modes
from kalis.modes import MODES
from kalis.schema import envelope

# Design thresholds, frozen here so a drift in config/kalis.json is a visible decision.
APPENDIX_A = {
    "allowed_lateness_s": 15, "history_min": 30, "finality_s": 120, "silence_s": 60, "max_speed_kmh": 180,
    "jump_max_records": 3, "dedupe_lru": 4096, "skew_threshold_s": 30, "skew_min_records": 20,
    "geofence_enter_records": 2, "geofence_exit_records": 2, "geofence_buffer_m": 20, "trip_start_kmh": 5,
    "trip_start_s": 30, "trip_end_s": 300, "match_tolerance_s": 30, "health_every_s": 10,
}


def test_engine_defaults_match_appendix_a():
    cfg = config.settings()
    assert {k: cfg[k] for k in APPENDIX_A} == APPENDIX_A


def test_scenario_has_appendix_b_shape():
    sc = config.load_json("scenario.json")
    assert sc["seeds"] == [1, 2, 3, 4, 5]
    assert sum(sc["burst_order"].values()) == pytest.approx(1.0)
    for key in ("release_delay_s", "outage_s", "dup_delay_s", "jump_km", "jump_len"):
        lo, hi = sc[key]
        assert lo <= hi


def test_topic_uses_team_prefix(tmp_path, monkeypatch):
    cfg = config.settings()
    cfg["kafka"]["team_prefix"] = "team-x."
    assert config.topic("raw", cfg) == "team-x." + cfg["kafka"]["topics"]["raw"]


def test_i18n_languages_have_identical_keys_and_text():
    en = config.load_json("i18n/en.json")
    ms = config.load_json("i18n/ms.json")
    assert set(en) == set(ms)
    assert all(isinstance(v, str) and v.strip() for v in [*en.values(), *ms.values()])
    for key in en:
        assert sorted(_placeholders(en[key])) == sorted(_placeholders(ms[key])), key


def _placeholders(text):
    import re
    return re.findall(r"\{(\w+)\}", text)


def test_messages_fallback(tmp_path, monkeypatch):
    (tmp_path / "i18n").mkdir()
    (tmp_path / "i18n" / "en.json").write_text(json.dumps({"a": "A", "b": "B"}))
    (tmp_path / "i18n" / "ms.json").write_text(json.dumps({"a": "AA"}))
    monkeypatch.setenv("KALIS_CONFIG_DIR", str(tmp_path))
    assert config.messages("ms") == {"a": "AA", "b": "B"}
    assert config.messages("fr") == {"a": "A", "b": "B"}


def test_envelope_shape_and_guards():
    env = envelope("record", "kalis", "d1", 1, 2, {"x": 1})
    assert env == {"v": 1, "kind": "record", "pipeline": "kalis", "device_id": "d1", "ts_event": 1, "ts_emit": 2,
                   "payload": {"x": 1}}
    with pytest.raises(ValueError):
        envelope("nope", "kalis", None, None, 0, {})
    with pytest.raises(ValueError):
        envelope("record", "nope", None, None, 0, {})


@pytest.mark.parametrize("mode", ["", "bogus", *MODES])
def test_main_rejects_missing_unknown_or_unbuilt_mode(mode, monkeypatch, capsys):
    monkeypatch.setattr(modes, "ENTRY_POINTS", {})
    monkeypatch.setenv("MODE", mode)
    assert main() == 2
    assert "kalis:" in capsys.readouterr().err


def test_main_runs_registered_mode(monkeypatch):
    monkeypatch.setattr(modes, "ENTRY_POINTS", {"web": "tests.test_config:_fake_entry"})
    monkeypatch.setenv("MODE", "WEB")
    assert main() == 7


def _fake_entry():
    return 7
