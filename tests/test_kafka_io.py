"""Kafka transport without a broker: settings from the environment, topic wiring, and the consume/produce loops."""

from __future__ import annotations

import pytest

from kalis import config, kafka_io, stream


def cfg():
    return config.settings()


def test_disabled_without_bootstrap():
    assert not kafka_io.enabled({})
    assert not kafka_io.enabled({"KAFKA_BOOTSTRAP_SERVERS": "  "})
    assert kafka_io.enabled({"KAFKA_BOOTSTRAP_SERVERS": "b:9093"})


def test_client_conf_maps_only_known_names():
    env = {"KAFKA_BOOTSTRAP_SERVERS": "b:9093", "KAFKA_SECURITY_PROTOCOL": "SASL_PLAINTEXT",
           "KAFKA_SASL_MECHANISM": "SCRAM-SHA-512", "KAFKA_SASL_USERNAME": "u", "KAFKA_SASL_PASSWORD": "p",
           "KAFKA_CONSOLE_PASSWORD": "never-passed"}
    conf = kafka_io.client_conf(env)
    assert conf == {"bootstrap.servers": "b:9093", "security.protocol": "SASL_PLAINTEXT",
                    "sasl.mechanism": "SCRAM-SHA-512", "sasl.username": "u", "sasl.password": "p"}


def test_client_conf_rejects_sasl_without_password():
    with pytest.raises(kafka_io.KafkaSetupError) as err:
        kafka_io.client_conf({"KAFKA_BOOTSTRAP_SERVERS": "b", "KAFKA_SECURITY_PROTOCOL": "SASL_SSL",
                              "KAFKA_SASL_USERNAME": "u"})
    assert "PASSWORD" in str(err.value)


def test_every_role_has_wiring_and_prefixed_names():
    c = cfg()
    pre = c["kafka"]["team_prefix"]
    for mode in stream.ROLES:
        t_in, t_out = kafka_io.topics_for(mode, c, {})
        assert t_out.startswith(pre)
        assert t_in is None if mode == "generator" else t_in.startswith(pre)
        assert kafka_io.group_for(mode, c, {}).startswith(pre)
    # the corrector and the naive pipeline read the same disturbed stream and write different topics
    assert kafka_io.topics_for("correct", c, {})[0] == kafka_io.topics_for("naive", c, {})[0]
    assert kafka_io.topics_for("correct", c, {})[1] != kafka_io.topics_for("naive", c, {})[1]


def test_env_overrides_prefix_topics_and_group():
    c = cfg()
    assert kafka_io.topics_for("inject", c, {"KAFKA_TOPIC_PREFIX": "t_"})[0].startswith("t_")
    env = {"KALIS_TOPIC_IN": "a", "KALIS_TOPIC_OUT": "b", "KALIS_GROUP": "g"}
    assert kafka_io.topics_for("correct", c, env) == ("a", "b")
    assert kafka_io.group_for("correct", c, env) == "g"
    with pytest.raises(kafka_io.KafkaSetupError):
        kafka_io.topics_for("web", c, {})


def test_idle_exit_default_streams_forever():
    c = cfg()
    assert kafka_io.idle_exit_s(c, {}) == float(c["kafka"]["idle_exit_s"])
    assert kafka_io.idle_exit_s(c, {"KALIS_IDLE_EXIT_S": "7.5"}) == 7.5


class Err:
    def __init__(self, code, fatal=False, retriable=True):
        self._code, self._fatal, self._retriable = code, fatal, retriable

    def code(self):
        return self._code

    def fatal(self):
        return self._fatal

    def retriable(self):
        return self._retriable

    def name(self):
        return f"E{self._code}"


class Msg:
    def __init__(self, value, err=None):
        self._value, self._err = value, err

    def value(self):
        return self._value

    def error(self):
        return self._err


class FakeConsumer:
    def __init__(self, items):
        self.items = list(items)

    def poll(self, _timeout):
        return self.items.pop(0) if self.items else None


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 1.0
        return self.t


def test_consume_skips_eof_tombstones_and_stops_when_idle():
    items = [Msg(b'{"a":1}'), Msg(None, Err(-191)), Msg(None), None, Msg(b'{"b":2}')]
    got = list(kafka_io.consume_lines(FakeConsumer(items), 0.1, 3, kafka_io.StopFlag(), clock=Clock(), eof_code=-191))
    assert got == ['{"a":1}', '{"b":2}']


def test_consume_raises_on_fatal_error():
    items = [Msg(None, Err(29, retriable=False))]
    with pytest.raises(kafka_io.KafkaSetupError):
        list(kafka_io.consume_lines(FakeConsumer(items), 0.1, 3, kafka_io.StopFlag(), clock=Clock()))


def test_consume_stops_on_flag():
    flag = kafka_io.StopFlag()
    flag.stop = True
    assert list(kafka_io.consume_lines(FakeConsumer([Msg(b"x")]), 0.1, 0, flag)) == []


class FakeProducer:
    def __init__(self, full_once=False, fail=False):
        self.sent, self.full_once, self.fail, self.pending = [], full_once, fail, []

    def produce(self, topic, value, key, on_delivery):
        if self.full_once:
            self.full_once = False
            raise BufferError
        self.sent.append((topic, key, value))
        self.pending.append(on_delivery)

    def poll(self, _t):
        while self.pending:
            self.pending.pop(0)(Err(1) if self.fail else None, None)

    def flush(self, _t):
        self.poll(0)
        return 0


def test_produce_keys_by_device_and_retries_full_queue():
    p = FakeProducer(full_once=True)
    n = kafka_io.produce_all(p, "t", [{"device_id": "d1", "kind": "record"}, {"device_id": None, "kind": "health"}], 1)
    assert n == 2
    assert [(t, k) for t, k, _ in p.sent] == [("t", b"d1"), ("t", None)]
    assert p.sent[0][2] == b'{"device_id":"d1","kind":"record"}'


def test_produce_reports_failed_delivery():
    with pytest.raises(kafka_io.KafkaSetupError):
        kafka_io.produce_all(FakeProducer(fail=True), "t", [{"device_id": "d"}], 1)


def test_stdio_and_role_agree(monkeypatch, capsys):
    """The stdio transport is a thin wrapper: its output is the role's output, line for line."""
    monkeypatch.delenv("KAFKA_BOOTSTRAP_SERVERS", raising=False)
    lines = ['{"device_id":"d1","ts_event":1700000000000,"lat":3.1,"lon":101.6}', "not json"]
    expected = [stream.encode(o) for o in stream.role_correct(lines)]
    monkeypatch.setattr("sys.stdin", iter(lines))
    assert stream.run_role("correct") == 0
    assert capsys.readouterr().out.splitlines() == expected
