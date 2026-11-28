"""Kafka transport: the same roles that read stdin and write stdout, reading and writing topics instead.

Selected when `KAFKA_BOOTSTRAP_SERVERS` is set. Connection settings come only from the runtime environment (never from
`config/` and never printed); topic names, consumer group and client tuning come from `config/kalis.json` `kafka`.
One message = one JSON envelope (UTF-8), keyed by `device_id` so a device's messages stay in one partition, in order.
ADR 0007.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Any

from kalis.stream import encode
from kalis.tally import Tally

# Runtime environment -> librdkafka setting. Only these are passed through; values are never logged.
ENV_TO_CLIENT = {
    "KAFKA_BOOTSTRAP_SERVERS": "bootstrap.servers",
    "KAFKA_SECURITY_PROTOCOL": "security.protocol",
    "KAFKA_SASL_MECHANISM": "sasl.mechanism",
    "KAFKA_SASL_USERNAME": "sasl.username",
    "KAFKA_SASL_PASSWORD": "sasl.password",
    "KAFKA_SSL_CA_LOCATION": "ssl.ca.location",
}


class KafkaSetupError(Exception):
    pass


def enabled(env: Mapping[str, str] | None = None) -> bool:
    return bool((env if env is not None else os.environ).get("KAFKA_BOOTSTRAP_SERVERS", "").strip())


def client_conf(env: Mapping[str, str]) -> dict[str, str]:
    """librdkafka connection settings from the environment. SASL needs both a username and a password."""
    conf = {key: env[name].strip() for name, key in ENV_TO_CLIENT.items() if env.get(name, "").strip()}
    if "bootstrap.servers" not in conf:
        raise KafkaSetupError("KAFKA_BOOTSTRAP_SERVERS is not set")
    if conf.get("security.protocol", "").upper().startswith("SASL") and not (
            conf.get("sasl.username") and conf.get("sasl.password")):
        raise KafkaSetupError("SASL is selected but KAFKA_SASL_USERNAME or KAFKA_SASL_PASSWORD is missing")
    return conf


def prefix(cfg: dict[str, Any], env: Mapping[str, str]) -> str:
    """Team prefix: `KAFKA_TOPIC_PREFIX` from the login wins over the configured default."""
    return env.get("KAFKA_TOPIC_PREFIX", "").strip() or cfg["kafka"]["team_prefix"]


def topics_for(mode: str, cfg: dict[str, Any], env: Mapping[str, str]) -> tuple[str | None, str]:
    """(input topic or None, output topic) for a mode. `KALIS_TOPIC_IN` / `KALIS_TOPIC_OUT` are full-name overrides,
    for a Condense Application whose input and output topics are picked in the console."""
    kafka = cfg["kafka"]
    wiring = kafka["modes"].get(mode)
    if wiring is None:
        raise KafkaSetupError(f"MODE={mode} has no Kafka wiring in config/kalis.json kafka.modes")
    pre = prefix(cfg, env)

    def name(short: str | None) -> str | None:
        return f"{pre}{kafka['topics'][short]}" if short else None

    t_in = env.get("KALIS_TOPIC_IN", "").strip() or name(wiring.get("in"))
    t_out = env.get("KALIS_TOPIC_OUT", "").strip() or name(wiring["out"])
    if t_out is None:
        raise KafkaSetupError(f"MODE={mode} has no output topic")
    return t_in, t_out


def group_for(mode: str, cfg: dict[str, Any], env: Mapping[str, str]) -> str:
    """Consumer group: one per mode, under the team prefix (the ACL only allows groups that start with it)."""
    return env.get("KALIS_GROUP", "").strip() or f"{prefix(cfg, env)}{cfg['kafka']['consumer_group']}-{mode}"


def consumer_conf(cfg: dict[str, Any], env: Mapping[str, str]) -> dict[str, Any]:
    """Configured consumer tuning; `KALIS_OFFSET_RESET` (`earliest` or `latest`) overrides where a new group starts.
    A live run starts its groups at `latest` so messages left in the topics by an earlier run are not mixed in."""
    conf = dict(cfg["kafka"]["consumer"])
    reset = env.get("KALIS_OFFSET_RESET", "").strip().lower()
    if reset:
        if reset not in ("earliest", "latest"):
            raise KafkaSetupError("KALIS_OFFSET_RESET must be earliest or latest")
        conf["auto.offset.reset"] = reset
    return conf


def idle_exit_s(cfg: dict[str, Any], env: Mapping[str, str]) -> float:
    """Seconds without a message before the role flushes and exits; 0 = run until stopped (the streaming default)."""
    raw = env.get("KALIS_IDLE_EXIT_S", "").strip()
    return float(raw) if raw else float(cfg["kafka"]["idle_exit_s"])


class StopFlag:
    """Set by SIGTERM/SIGINT so the consume loop ends cleanly and the role can flush what it holds."""

    def __init__(self) -> None:
        self.stop = False

    def install(self) -> None:
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, self._set)

    def _set(self, *_: Any) -> None:
        self.stop = True


def consume_lines(consumer: Any, poll_s: float, idle_s: float, flag: StopFlag,
                  on_poll: Callable[[], None] = lambda: None, clock: Callable[[], float] = time.monotonic,
                  eof_code: int | None = None) -> Iterator[str]:
    """Message values as text lines. Ends on the stop flag, or after `idle_s` quiet seconds when `idle_s` > 0."""
    last = clock()
    while not flag.stop:
        on_poll()
        msg = consumer.poll(poll_s)
        if msg is None:
            if idle_s > 0 and clock() - last >= idle_s:
                return
            continue
        err = msg.error()
        if err is not None:
            if eof_code is not None and err.code() == eof_code:
                continue
            if err.fatal() or not err.retriable():
                raise KafkaSetupError(f"consumer error: {err.name()}")
            continue
        last = clock()
        value = msg.value()
        if value is None:
            continue
        yield value.decode("utf-8", errors="replace")


def produce_all(producer: Any, topic: str, objs: Iterable[dict[str, Any]], flush_timeout_s: float) -> int:
    """Send every envelope, keyed by device. A full local queue is drained, never dropped."""
    failed: list[str] = []

    def report(err: Any, _msg: Any) -> None:
        if err is not None:
            failed.append(err.name() if hasattr(err, "name") else str(err))

    n = 0
    for obj in objs:
        key = obj.get("device_id")
        value = encode(obj).encode("utf-8")
        while True:
            try:
                producer.produce(topic, value=value, key=key.encode("utf-8") if key else None, on_delivery=report)
                break
            except BufferError:
                producer.poll(0.5)
        producer.poll(0)
        n += 1
    left = producer.flush(flush_timeout_s)
    if left or failed:
        raise KafkaSetupError(f"{left} messages not delivered, {len(failed)} failed ({', '.join(sorted(set(failed)))})")
    return n


def run(mode: str, role: Callable[[Iterable[str]], Iterator[dict[str, Any]]], cfg: dict[str, Any],
        env: Mapping[str, str] | None = None) -> int:
    """Wire a role between its input and output topics and run it until stopped (or idle, when set)."""
    from confluent_kafka import Consumer, KafkaError, Producer

    env = dict(os.environ if env is None else env)
    try:
        conf = client_conf(env)
        t_in, t_out = topics_for(mode, cfg, env)
        cons_conf = consumer_conf(cfg, env)
    except KafkaSetupError as err:
        print(f"kalis: {err}", file=sys.stderr)
        return 2
    kafka = cfg["kafka"]
    producer = Producer({**conf, **kafka["producer"]})
    flag = StopFlag()
    flag.install()
    consumer = None
    if t_in is not None:
        consumer = Consumer({**conf, **cons_conf, "group.id": group_for(mode, cfg, env)})
        consumer.subscribe([t_in])
    print(f"kalis: MODE={mode} {t_in or '-'} -> {t_out}", file=sys.stderr)
    tally = Tally(mode, float(kafka["tally_s"]))

    def on_poll() -> None:
        producer.poll(0)
        tally.tick()

    try:
        lines: Iterable[str] = () if consumer is None else tally.counted_in(consume_lines(
            consumer, float(kafka["poll_s"]), idle_exit_s(cfg, env), flag,
            on_poll=on_poll, eof_code=KafkaError._PARTITION_EOF))
        n = produce_all(producer, t_out, tally.counted_out(role(lines)), float(kafka["flush_timeout_s"]))
    except KafkaSetupError as err:
        print(f"kalis: {err}", file=sys.stderr)
        return 1
    finally:
        if consumer is not None:
            consumer.close()
        tally.tick(force=True)
    print(f"kalis: MODE={mode} wrote {n} messages to {t_out}", file=sys.stderr)
    return 0
