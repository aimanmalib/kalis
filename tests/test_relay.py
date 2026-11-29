"""MODE=relay (ADR 0011): topic -> dashboard stream routing, batching, retries; truth side only from `injected`."""

import json

import pytest

from kalis import config, kafka_io, relay
from kalis.web.ingest import STREAM_KINDS


def _env(kind, pipeline="kalis", dev="truck-01"):
    return json.dumps({"v": 1, "kind": kind, "pipeline": pipeline, "device_id": dev, "ts_event": 1, "ts_emit": 2,
                       "payload": {"lat": 1.0, "lon": 2.0}}).encode()


@pytest.fixture
def cfg():
    return config.settings()


def test_routes_cover_the_three_dashboard_streams_with_allowed_kinds(cfg):
    router = relay.Router(cfg, {})
    streams = {s for s, _ in router.routes.values()}
    assert streams == set(config.load_json("web.json")["streams"])
    for stream, kinds in router.routes.values():
        assert kinds <= STREAM_KINDS[stream]  # the dashboard would refuse anything else with 422
    assert all(t.startswith(cfg["kafka"]["team_prefix"]) for t in router.routes)
    assert relay.Router(cfg, {"KAFKA_TOPIC_PREFIX": "x_"}).routes.keys() >= {"x_out", "x_injected"}


def test_injected_topic_passes_truth_and_labels_only(cfg):
    router = relay.Router(cfg, {})
    pre = cfg["kafka"]["team_prefix"]
    for kind in ("record", "truth", "label", "record"):
        router.add(f"{pre}injected", _env(kind, "truth"))
    router.add(f"{pre}unknown", _env("truth"))
    router.add(f"{pre}out", b"not json")
    kinds = [json.loads(line)["kind"] for line in router.buf["truth"]]
    assert kinds == ["truth", "label"] and router.dropped == 2


def test_pump_batches_flushes_on_time_and_at_end(cfg):
    pre = cfg["kafka"]["team_prefix"]
    rcfg = {**cfg["kafka"]["relay"], "batch": 2, "flush_s": 5}
    router = relay.Router({**cfg, "kafka": {**cfg["kafka"], "relay": rcfg}}, {})
    posted = []
    t = [0.0]

    def clock():
        t[0] += 1
        return t[0]

    msgs = [(f"{pre}out", _env("record")), (f"{pre}out", _env("event")), (f"{pre}naive_out", _env("record", "naive")),
            None, None, None, None, None, (f"{pre}injected", _env("truth", "truth"))]
    sent = relay.pump(msgs, router, lambda s, b: posted.append((s, b.count(b"\n") + 1)) or 200, rcfg, clock, lambda s: None)
    assert posted[0] == ("kalis", 2)          # full batch at once
    assert ("naive", 1) in posted             # partial batch flushed by time
    assert posted[-1] == ("truth", 1)         # remainder at the end
    assert sent == {"kalis": 2, "naive": 1, "truth": 1}


def test_deliver_retries_busy_drops_bad_and_gives_up():
    codes = iter([0, 429, 503, 200])
    slept = []
    assert relay.deliver(lambda s, b: next(codes), "kalis", b"x", 10, 0.5, slept.append)
    assert slept == [0.5, 0.5, 0.5]
    assert not relay.deliver(lambda s, b: 422, "kalis", b"x", 10, 0.5, slept.append)
    with pytest.raises(kafka_io.KafkaSetupError):
        relay.deliver(lambda s, b: 503, "kalis", b"x", 3, 0, lambda s: None)


def test_relay_refuses_to_start_without_url_or_token(capsys):
    assert relay.run_relay({"KAFKA_BOOTSTRAP_SERVERS": "b:9093"}) == 2
    assert "KALIS_RELAY_URL" in capsys.readouterr().err


def test_offset_reset_override(cfg):
    assert kafka_io.consumer_conf(cfg, {"KALIS_OFFSET_RESET": "latest"})["auto.offset.reset"] == "latest"
    assert kafka_io.consumer_conf(cfg, {}) == cfg["kafka"]["consumer"]
    with pytest.raises(kafka_io.KafkaSetupError):
        kafka_io.consumer_conf(cfg, {"KALIS_OFFSET_RESET": "middle"})


def test_poster_names_itself_instead_of_the_default_urllib_agent(monkeypatch):
    # Cloudflare answers `Python-urllib/x.y` with 403 (error 1010); measured from the Condense workspace, ADR 0024.
    seen = {}

    class _Resp:
        status = 202

        def read(self):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    def fake_urlopen(req, timeout):
        seen["agent"], seen["url"], seen["timeout"] = req.get_header("User-agent"), req.full_url, timeout
        return _Resp()

    monkeypatch.setattr(relay.urllib.request, "urlopen", fake_urlopen)
    agent = relay.user_agent({}, "https://dash.example/")
    assert relay.http_poster("https://dash.example/", "tok", 3.0, agent)("kalis", b"{}") == 202
    assert seen == {"agent": agent, "url": "https://dash.example/ingest/tok/kalis", "timeout": 3.0}
    assert agent.startswith("kalis-relay/") and agent.endswith("(+https://dash.example)") and "urllib" not in agent
    assert relay.user_agent({"KALIS_RELAY_USER_AGENT": " other/1 "}, "https://dash.example") == "other/1"
