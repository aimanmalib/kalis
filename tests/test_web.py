"""MODE=web: ingest API rules (PRD 4.10), page rendering in both languages, live state and the snapshot."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kalis import config
from kalis.modes import resolve
from kalis.schema import envelope
from kalis.web.app import create_app
from kalis.web.ingest import ClientAddress, RateLimiter
from kalis.web.pages import pick_lang

TOKEN = "t" * 43


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app(token=TOKEN, state_dir=tmp_path)) as c:
        yield c


def rec(dev="d1", ts=1_000, pipeline="kalis", kind="record"):
    return envelope(kind, pipeline, dev, ts, ts + 5, {"device_id": dev, "ts_event": ts, "lat": 12.97, "lon": 77.59,
                                                     "speed_kmh": 30.0})


def post(client, stream, data, token=TOKEN):
    body = data if isinstance(data, (bytes, str)) else json.dumps(data)
    return client.post(f"/ingest/{token}/{stream}", content=body)


def test_wrong_token_is_403(client):
    assert post(client, "kalis", rec(), token="x" * 43).status_code == 403


def test_unknown_stream_is_404(client):
    assert post(client, "elsewhere", rec()).status_code == 404


def test_body_over_limit_is_413(client):
    limit = config.load_json("web.json")["ingest"]["body_max_bytes"]
    big = json.dumps([rec(ts=i) for i in range(limit // 100)])
    assert len(big) > limit
    assert post(client, "kalis", big).status_code == 413


@pytest.mark.parametrize("bad", [
    b"not json",
    json.dumps({"v": 2, "kind": "record", "pipeline": "kalis", "ts_emit": 1, "payload": {}}),
    json.dumps({**rec(), "kind": "truth"}),  # truth envelopes do not belong on the kalis stream
    json.dumps(rec(pipeline="naive")),  # pipeline does not match the stream
    json.dumps({**rec(), "payload": {"lat": "north"}}),
    json.dumps({**rec(), "ts_emit": "soon"}),
])
def test_bad_schema_is_422(client, bad):
    assert post(client, "kalis", bad).status_code == 422


def test_accepts_object_array_and_json_lines(client):
    assert post(client, "kalis", rec()).json() == {"accepted": 1, "stream": "kalis"}
    assert post(client, "naive", [rec(pipeline="naive"), rec(ts=2_000, pipeline="naive")]).json()["accepted"] == 2
    lines = "\n".join(json.dumps(rec(ts=t, pipeline="truth", kind="truth")) for t in (1_000, 2_000, 3_000))
    assert post(client, "truth", lines).json()["accepted"] == 3
    state = client.get("/api/state").json()
    assert state["counts"] == {"kalis": 1, "naive": 2, "truth": 3}
    assert [v["d"] for v in state["vehicles"]] == ["d1"]


def test_rate_limit_per_token():
    now = [0.0]
    lim = RateLimiter(rate_per_s=1, burst=2, clock=lambda: now[0])
    assert [lim.allow("a"), lim.allow("a"), lim.allow("a"), lim.allow("b")] == [True, True, False, True]
    now[0] = 1.0
    assert lim.allow("a")


def test_cf_header_trusted_only_from_cloudflare():
    ca = ClientAddress(config.load_json("web.json")["cloudflare_ranges"])
    assert ca.resolve("172.18.0.5", "1.2.3.4") == "172.18.0.5"
    assert ca.resolve("173.245.48.10", "1.2.3.4") == "1.2.3.4"


@pytest.mark.parametrize("path", ["/", "/health", "/about"])
@pytest.mark.parametrize("lang", ["en", "ms"])
def test_pages_render_every_key(client, path, lang):
    r = client.get(f"{path}?lang={lang}")
    assert r.status_code == 200
    assert "{{" not in r.text
    assert f'<html lang="{lang}">' in r.text
    assert config.messages(lang)["nav.about"] in r.text
    assert "no-transform" in r.headers["cache-control"]
    assert "default-src 'self'" in r.headers["content-security-policy"]


def test_device_page_404_until_data_then_200(client):
    assert client.get("/device/d9").status_code == 404
    post(client, "kalis", rec(dev="d9"))
    assert client.get("/device/d9").status_code == 200
    assert client.get("/api/device/d9").json()["trails"]["kalis"][0][2:] == [12.97, 77.59]


def test_language_choice():
    assert pick_lang("ms", "en-GB") == "ms"
    assert pick_lang(None, "ms-MY,ms;q=0.9,en;q=0.5") == "ms"
    assert pick_lang("fr", "fr-FR") == "en"


def test_snapshot_survives_restart(tmp_path):
    with TestClient(create_app(token=TOKEN, state_dir=tmp_path)) as c:
        post(c, "kalis", [rec(ts=1_000), rec(ts=2_000)])
    with TestClient(create_app(token=TOKEN, state_dir=tmp_path)) as c:
        assert c.get("/api/state").json()["counts"]["kalis"] == 2


def test_web_mode_is_registered():
    assert resolve("web").__name__ == "run_web"


def test_live_metrics_use_the_measurer(client):
    truth = [rec(ts=t, pipeline="truth", kind="truth") for t in range(0, 60_000, 1_000)]
    post(client, "truth", truth)
    m = client.app.state.live.metrics(force=True)
    assert m["truth_records"] == 60 and set(m) >= {"naive", "kalis"}
    assert m["kalis"]["fp"] == 0


def test_feed_names_the_geofence_site(client):
    ev = envelope("event", "kalis", "d1", 1_000, 1_500, {"id": "e1", "site_id": "cust-hebbal", "site_class": "customer",
                                                         "type": "ENTER", "ts_event": 1_000, "status": "final"})
    post(client, "kalis", ev)
    item = client.get("/api/state").json()["feed"][0]
    assert item["site"] == "cust-hebbal" and item["site_name"] != "cust-hebbal" and item["site_name"]


def test_feed_page_size_comes_from_config(client):
    from kalis import config

    assert client.get("/api/map").json()["feed_visible"] == config.load_json("web.json")["feed_visible"]


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_feed_filter_and_short_language_link_render(client, lang):
    from kalis import config

    msgs = config.messages(lang)
    body = client.get(f"/?lang={lang}").text
    assert body.count('role="radio"') == 3
    for key in ("live.filter_all", "live.filter_all_short", "live.filter_kalis", "live.filter_naive", "lang.short"):
        assert f">{msgs[key]}<" in body


def test_site_names_paint_after_truck_layer():
    # A truck stopped at a site must not cover the site's name: the names layer is appended after the vehicles layer.
    src = (Path(__file__).resolve().parent.parent / "static" / "app.js").read_text(encoding="utf-8")
    base = src[src.index("function drawBase"):src.index("// ---- live page")]
    assert 'class: "vehicles"' in base and 'class: "site-names"' in base
    assert base.index('class: "vehicles"') < base.index('class: "site-names"')
    assert '"site-name", "data-label": "site" }, names)' in base


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_live_page_names_the_user_links_and_data_path(client, lang):
    msgs, web = config.messages(lang), config.load_json("web.json")
    html = client.get(f"/?lang={lang}").text
    assert "{{" not in html
    for key in ("live.for", "path.title", "path.correct", "path.naive", "metric.false_exits", "metric.awaiting", "map.osm"):
        assert msgs[key].replace("'", "&#x27;") in html, key
    assert msgs[f"path.where_{web['blocks_on']}"].replace("'", "&#x27;") in html
    for url in web["links"].values():
        assert f'href="{url}"' in html  # an empty url renders href="" and the stylesheet hides it
    assert "median_err" not in html
