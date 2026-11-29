"""The "Try it" page (ADR 0036): the visitor's dead zone goes through the real pipelines, and the API refuses bad input."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from kalis import config
from kalis.web import try_run
from kalis.web.app import create_app


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    with TestClient(create_app(token="t" * 43, state_dir=tmp_path_factory.mktemp("state"))) as c:
        yield c


def wrong(side):
    return side["false"] + len(side["missed"])


def test_default_dead_zone_fools_the_naive_pipeline_and_not_kalis():
    b = try_run.bounds()
    r = try_run.run(b["default"], False, False, False)
    assert [e["type"] for e in r["truth"]] == ["ENTER", "EXIT"]
    assert r["outage"]["from"] < r["truth"][1]["ts_event"] < r["outage"]["to"]  # the truck leaves inside the dead zone
    assert r["naive"]["false"] > 0
    assert wrong(r["kalis"]) == 0 and r["kalis"]["withdrawn"] == 0
    assert all(a["verdict"] == "correct" and a["steps"][-1]["status"] == "final" for a in r["kalis"]["alerts"])


def test_with_full_coverage_both_pipelines_are_right():
    r = try_run.run(0, False, False, False)
    assert r["outage"] is None and r["records"]["backlog"] == 0
    assert wrong(r["naive"]) == 0 and wrong(r["kalis"]) == 0


@pytest.mark.parametrize("args", [(120, False, True, False), (360, True, False, True), (600, True, True, True)])
def test_each_disturbance_changes_the_naive_answer_but_not_kalis(args):
    plain = try_run.run(args[0], False, False, False)
    r = try_run.run(*args)
    assert r["naive"]["false"] > plain["naive"]["false"]
    assert wrong(r["kalis"]) == 0


def test_backlog_arrives_after_live_records_oldest_first_unless_shuffled():
    web = config.load_json("web.json")
    t = web["try"]
    lat0, lon0, _ = try_run._site(config.load_json("geofences.geojson"), t["site_id"])
    recs = try_run.clean_track(t, lat0, lon0)
    envs, window, counts = try_run.arrivals(t, recs, 300, dups=False, jump=False, shuffle=False)
    back = [e["ts_event"] for e in envs if window["from"] <= e["ts_event"] < window["to"]]
    assert back == sorted(back) and len(back) == counts["backlog"] == 300
    first_back = next(i for i, e in enumerate(envs) if window["from"] <= e["ts_event"] < window["to"])
    assert envs[first_back - 1]["ts_event"] >= window["to"]  # a live record after reconnecting came first
    mixed, _, _ = try_run.arrivals(t, recs, 300, dups=False, jump=False, shuffle=True)
    assert [e["ts_event"] for e in mixed if window["from"] <= e["ts_event"] < window["to"]] != back
    doubled, _, n = try_run.arrivals(t, recs, 300, dups=True, jump=False, shuffle=False)
    assert len(doubled) == len(envs) + 300 and n["duplicates"] == 300


def test_api_answers_and_refuses_bad_input(client):
    ok = client.get("/api/try?outage_s=360&dups=1&jump=0&shuffle=1")
    assert ok.status_code == 200 and ok.json()["params"] == {"outage_s": 360, "dups": True, "jump": False, "shuffle": True}
    assert client.get("/api/try").json()["params"]["outage_s"] == try_run.bounds()["default"]
    step, top = try_run.bounds()["step"], try_run.bounds()["max"]
    for bad in (f"outage_s={step + 1}", f"outage_s={top + step}", "outage_s=-30", "outage_s=abc", "outage_s=1e3",
                "outage_s=9999999999", "dups=maybe", "shuffle=2"):
        assert client.get(f"/api/try?{bad}").status_code == 422, bad


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_try_page_renders_every_key_and_its_script(client, lang):
    r = client.get(f"/try?lang={lang}")
    assert r.status_code == 200 and "{{" not in r.text
    b = try_run.bounds()
    assert f'max="{b["max"]}" step="{b["step"]}"' in r.text and f'value="{b["default"]}"' in r.text
    assert '<script src="/static/try.js?v=' in r.text
    msgs = config.messages(lang)
    for key in ("try.h1", "try.outage", "try.dups", "try.jump", "try.shuffle", "try.truth_h", "try.screen_h", "try.naive_h"):
        assert msgs[key] in r.text, key
    assert 'href="/try?lang=' in client.get(f"/?lang={lang}").text  # the live page and the nav link to it


def test_every_text_the_script_asks_for_exists():
    import re
    from pathlib import Path

    src = (Path(__file__).resolve().parent.parent / "static" / "try.js").read_text(encoding="utf-8")
    keys = set(re.findall(r't\("([a-z_]+\.[a-z_]+)"', src))
    keys |= {f"try.v_{v}" for v in ("correct", "false", "withdrawn", "provisional", "missed")}
    keys |= {f"try.leg_{v}" for v in ("enter", "exit")} | {f"status.{s}" for s in ("provisional", "final", "retract")}
    for lang in ("en", "ms"):
        missing = keys - set(config.messages(lang))
        assert not missing, (lang, missing)
