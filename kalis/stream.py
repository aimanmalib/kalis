"""Roles over a stream of text lines, and the stdio transport: one JSON object per line on stdin/stdout.

Each role takes lines and yields envelopes; `kalis.kafka_io` runs the same roles between Kafka topics. Reading never stops on a bad
line: it becomes a `quarantine` envelope with the adapter's reason.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from typing import Any, TextIO

from kalis import config
from kalis.adapter import adapt
from kalis.schema import CANONICAL_FIELDS, envelope


def canonical_map(kit_map: dict[str, Any]) -> dict[str, Any]:
    """Identity mapping for messages that are already canonical (the backup generator's output)."""
    return {"fields": {f: {"path": f, "unit": "ms"} if f == "ts_event" else {"path": f} for f in CANONICAL_FIELDS},
            "ts_valid_range_ms": kit_map["ts_valid_range_ms"]}


def decode(lines: Iterable[str], kit_map: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Canonical record or kit message -> canonical record; anything else -> a quarantine envelope."""
    ident = canonical_map(kit_map)
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            doc: Any = json.loads(line)
        except ValueError:
            doc = line
        use = ident if isinstance(doc, dict) and "device_id" in doc and "ts_event" in doc else kit_map
        got = adapt(doc, use)
        if got.ok:
            yield got.record
        else:
            yield envelope("quarantine", "truth", None, None, int(time.time() * 1000),
                           {"reason": got.reason, "raw": line[:512]})


def encode(obj: dict[str, Any]) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def write_all(objs: Iterable[dict[str, Any]], out: TextIO) -> int:
    n = 0
    for obj in objs:
        out.write(encode(obj) + "\n")
        n += 1
    out.flush()
    return n


def seed_from_env(scenario: dict[str, Any]) -> int:
    """`SEED` from the environment, else the first scenario seed."""
    raw = os.environ.get("SEED", "").strip()
    return int(raw) if raw else int(scenario["seeds"][0])


def role_generator(_lines: Iterable[str]) -> Iterator[dict[str, Any]]:
    from kalis import live
    from kalis.generator import generate

    sc = config.load_json("scenario.json")
    if not live.enabled():
        yield from generate(seed_from_env(sc), sc)
        return
    yield from live.paced(generate(seed_from_env(sc), sc, endless=True), config.settings()["live"])


def role_inject(lines: Iterable[str]) -> Iterator[dict[str, Any]]:
    from kalis.generator import load_routes
    from kalis.inject import Injector, pick_dead_zones

    sc = config.load_json("scenario.json")
    seed = seed_from_env(sc)
    inj = Injector(seed, sc, pick_dead_zones(seed, sc, load_routes()))
    for item in decode(lines, config.load_json("kit-map.json")):
        if item.get("kind") == "quarantine":
            yield item
        else:
            yield from inj.feed(item)
    yield from inj.flush()


def read_envelopes(lines: Iterable[str]) -> Iterator[Any]:
    """JSON lines -> parsed objects; a line that is not JSON comes out as the raw string (the reader decides)."""
    for line in lines:
        line = line.strip()
        if line:
            try:
                yield json.loads(line)
            except ValueError:
                yield line


def role_correct(lines: Iterable[str]) -> Iterator[dict[str, Any]]:
    from kalis.pipeline import KalisPipeline

    corr = KalisPipeline(config.settings(), canonical_map(config.load_json("kit-map.json")))
    for env in read_envelopes(lines):
        yield from corr.feed(env)
    yield from corr.flush()


def role_naive(lines: Iterable[str]) -> Iterator[dict[str, Any]]:
    from kalis.naive import NaivePipeline

    naive = NaivePipeline(config.settings(), canonical_map(config.load_json("kit-map.json")))
    for env in read_envelopes(lines):
        yield from naive.feed(env)
    yield from naive.flush()


ROLES: dict[str, Callable[[Iterable[str]], Iterator[dict[str, Any]]]] = {
    "generator": role_generator, "inject": role_inject, "correct": role_correct, "naive": role_naive}


def run_role(mode: str) -> int:
    """Kafka topics when `KAFKA_BOOTSTRAP_SERVERS` is set, otherwise JSON lines on stdin/stdout."""
    from kalis import kafka_io

    if kafka_io.enabled():
        return kafka_io.run(mode, ROLES[mode], config.settings())
    source: Iterable[str] = () if mode == "generator" else sys.stdin
    write_all(ROLES[mode](source), sys.stdout)
    return 0


def run_generator() -> int:
    return run_role("generator")


def run_inject() -> int:
    return run_role("inject")


def run_correct() -> int:
    return run_role("correct")


def run_naive() -> int:
    return run_role("naive")
