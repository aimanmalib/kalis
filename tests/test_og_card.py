"""Share card guard (tools/og_image.py, ADR 0010): the card is never made from a dashboard holding replay data."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from fastapi.testclient import TestClient

from kalis.schema import envelope
from kalis.web.app import create_app

TOOL = Path(__file__).resolve().parent.parent / "tools" / "og_image.py"
TOKEN = "t" * 43


def load_tool():
    spec = importlib.util.spec_from_file_location("og_image", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_empty_dashboard_may_be_captured(tmp_path):
    with TestClient(create_app(token=TOKEN, state_dir=tmp_path)) as c:
        assert load_tool().fed_streams(c.get("/api/state").json()) == []


def test_fed_dashboard_is_refused(tmp_path):
    rec = envelope("record", "naive", "d1", 1_000, 1_005,
                   {"device_id": "d1", "ts_event": 1_000, "lat": 12.97, "lon": 77.59, "speed_kmh": 30.0})
    with TestClient(create_app(token=TOKEN, state_dir=tmp_path)) as c:
        assert c.post(f"/ingest/{TOKEN}/naive", content=json.dumps(rec)).status_code == 200
        assert "naive" in load_tool().fed_streams(c.get("/api/state").json())


def test_main_refuses_before_capturing(monkeypatch, tmp_path):
    tool = load_tool()

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"counts": {"naive": 5, "kalis": 0, "truth": 0}, "feed": [], "vehicles": []}).encode()

    monkeypatch.setattr(tool.urllib.request, "urlopen", lambda *a, **k: Resp())
    out = tmp_path / "og.png"
    monkeypatch.setattr("sys.argv", ["og_image.py", "--url", "http://x", "--out", str(out)])
    assert tool.main() == 2
    assert not out.exists()
