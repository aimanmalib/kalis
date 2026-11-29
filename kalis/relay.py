"""MODE=relay (ADR 0011): Kafka topics -> the dashboard's `POST /ingest/<token>/<stream>`.

The Condense workspace has no HTTPS output connector, so this role carries `out`, `naive_out` and the truth side of `injected`
to the dashboard. The same image runs it on the host or as a custom connector in Condense. Topic -> stream
and the kinds that pass come from `config/kalis.json` `kafka.relay`; the dashboard URL and ingest token from the runtime
environment only (`KALIS_RELAY_URL`, `KALIS_INGEST_TOKEN`), never printed.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from kalis import __version__, config, kafka_io
from kalis.tally import Tally

Poster = Callable[[str, bytes], int]  # (stream, body) -> HTTP status


class Router:
    """Topic name -> (dashboard stream, allowed kinds); buffers envelopes per stream until a batch is due."""

    def __init__(self, cfg: dict[str, Any], env: Mapping[str, str]):
        relay = cfg["kafka"]["relay"]
        pre = kafka_io.prefix(cfg, env)
        topics = cfg["kafka"]["topics"]
        self.routes = {f"{pre}{topics[short]}": (r["stream"], frozenset(r["kinds"])) for short, r in relay["topics"].items()}
        self.batch = int(relay["batch"])
        self.flush_s = float(relay["flush_s"])
        self.buf: dict[str, list[str]] = {stream: [] for stream, _ in self.routes.values()}
        self.dropped = 0

    def add(self, topic: str, value: bytes | None) -> str | None:
        """Keep one message when its kind belongs on the topic's stream; return the stream when its batch is full."""
        route = self.routes.get(topic)
        if route is None or value is None:
            self.dropped += 1
            return None
        stream, kinds = route
        try:
            env = json.loads(value)
        except ValueError:
            self.dropped += 1
            return None
        if not isinstance(env, dict) or env.get("kind") not in kinds:
            return None  # e.g. the disturbed records on `injected`: the dashboard only needs truth and labels from it
        self.buf[stream].append(json.dumps(env, separators=(",", ":"), ensure_ascii=False))
        return stream if len(self.buf[stream]) >= self.batch else None

    def take(self, stream: str) -> bytes:
        body, self.buf[stream] = "\n".join(self.buf[stream]).encode("utf-8"), []
        return body


def user_agent(env: Mapping[str, str], url: str) -> str:
    """The relay names itself: Cloudflare in front of the dashboard answers the default `Python-urllib/x.y` agent with
    403 (error 1010), so a relay running outside our host never reached the dashboard (ADR 0024)."""
    return env.get("KALIS_RELAY_USER_AGENT", "").strip() or f"kalis-relay/{__version__} (+{url.rstrip('/')})"


def http_poster(url: str, token: str, timeout_s: float, agent: str = f"kalis-relay/{__version__}") -> Poster:
    def post(stream: str, body: bytes) -> int:
        req = urllib.request.Request(f"{url.rstrip('/')}/ingest/{token}/{stream}", data=body, method="POST",
                                     headers={"Content-Type": "application/x-ndjson", "User-Agent": agent})
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                resp.read()
                return resp.status
        except urllib.error.HTTPError as err:
            return err.code
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            return 0
    return post


def deliver(post: Poster, stream: str, body: bytes, retries: int, retry_s: float,
            sleep: Callable[[float], None] = time.sleep) -> bool:
    """Post one batch. Rate limits, server errors and a dashboard that is restarting are retried; a 4xx other than 429
    means the batch itself is wrong (logged, dropped) so one bad batch never stops the stream."""
    for _ in range(max(1, retries)):
        status = post(stream, body)
        if 200 <= status < 300:
            return True
        if status not in (0, 429) and 400 <= status < 500:
            print(f"kalis: relay {stream} batch refused with HTTP {status}, dropped", file=sys.stderr)
            return False
        sleep(retry_s)
    raise kafka_io.KafkaSetupError(f"relay: dashboard did not accept {stream} after {retries} tries")


def pump(messages: Iterable[tuple[str, bytes | None] | None], router: Router, post: Poster, relay_cfg: dict[str, Any],
         clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
         tally: Tally | None = None) -> dict[str, int]:
    """Route messages (None = an empty poll) and post full batches, plus partial ones every `flush_s`. Returns posted counts.
    `tally` (optional) gets the messages read and the envelopes posted per stream, for the 30 s count line."""
    sent = {stream: 0 for stream in router.buf}
    tally = tally or Tally("relay", 0, clock=clock, write=lambda _line: None)
    retries, retry_s = int(relay_cfg["retries"]), float(relay_cfg["retry_s"])

    def flush(stream: str) -> None:
        n = len(router.buf[stream])
        if n and deliver(post, stream, router.take(stream), retries, retry_s, sleep):
            sent[stream] += n
            tally.counts["out"] += n
            tally.add(f"posted_{stream}", n)
        elif n:
            tally.add("refused", n)

    last = clock()
    for item in messages:
        tally.tick()
        if item is not None:
            tally.took()
            full = router.add(*item)
            if full:
                flush(full)
        if clock() - last >= router.flush_s:
            for stream in router.buf:
                flush(stream)
            last = clock()
    for stream in router.buf:
        flush(stream)
    return sent


def kafka_messages(consumer: Any, poll_s: float, idle_s: float, flag: kafka_io.StopFlag, eof_code: int):
    """(topic, value) per message, None per empty poll (so partial batches still flush on time)."""
    last = time.monotonic()
    while not flag.stop:
        msg = consumer.poll(poll_s)
        if msg is None:
            if idle_s > 0 and time.monotonic() - last >= idle_s:
                return
            yield None
            continue
        err = msg.error()
        if err is not None:
            if err.code() == eof_code or (err.retriable() and not err.fatal()):
                continue
            raise kafka_io.KafkaSetupError(f"consumer error: {err.name()}")
        last = time.monotonic()
        yield msg.topic(), msg.value()


def run_relay(env: Mapping[str, str] | None = None) -> int:
    from confluent_kafka import Consumer, KafkaError

    env = dict(os.environ if env is None else env)
    cfg = config.settings()
    relay = cfg["kafka"]["relay"]
    url, token = env.get("KALIS_RELAY_URL", "").strip(), env.get("KALIS_INGEST_TOKEN", "").strip()
    try:
        if not url or not token:
            raise kafka_io.KafkaSetupError("MODE=relay needs KALIS_RELAY_URL and KALIS_INGEST_TOKEN")
        conf = kafka_io.client_conf(env)
        cons_conf = kafka_io.consumer_conf(cfg, env)
    except kafka_io.KafkaSetupError as err:
        print(f"kalis: {err}", file=sys.stderr)
        return 2
    router = Router(cfg, env)
    group = env.get("KALIS_GROUP", "").strip() or f"{kafka_io.prefix(cfg, env)}{relay['group']}"
    consumer = Consumer({**conf, **cons_conf, "group.id": group})
    consumer.subscribe(sorted(router.routes))
    flag = kafka_io.StopFlag()
    flag.install()
    print(f"kalis: MODE=relay {', '.join(sorted(router.routes))} -> dashboard", file=sys.stderr)
    tally = Tally("relay", float(cfg["kafka"]["tally_s"]))
    try:
        sent = pump(kafka_messages(consumer, float(cfg["kafka"]["poll_s"]), kafka_io.idle_exit_s(cfg, env), flag,
                                   KafkaError._PARTITION_EOF),
                    router, http_poster(url, token, float(relay["timeout_s"]), user_agent(env, url)), relay, tally=tally)
    except kafka_io.KafkaSetupError as err:
        print(f"kalis: {err}", file=sys.stderr)
        return 1
    finally:
        consumer.close()
        tally.tick(force=True)
    print(f"kalis: MODE=relay posted {json.dumps(sent)} (skipped {router.dropped} unreadable)", file=sys.stderr)
    return 0
