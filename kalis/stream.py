"""Line transport for the generator and injector: one JSON object per line on stdin/stdout.

Kafka I/O replaces the transport in the Docker slice; the roles themselves only see dicts. Reading never stops on a bad
line: it becomes a `quarantine` envelope with the adapter's reason.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Iterable, Iterator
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


def run_generator() -> int:
    from kalis.generator import generate

    sc = config.load_json("scenario.json")
    write_all(generate(seed_from_env(sc), sc), sys.stdout)
    return 0


def run_inject() -> int:
    from kalis.generator import load_routes
    from kalis.inject import Injector, pick_dead_zones

    sc = config.load_json("scenario.json")
    seed = seed_from_env(sc)
    inj = Injector(seed, sc, pick_dead_zones(seed, sc, load_routes()))
    kit_map = config.load_json("kit-map.json")

    def run() -> Iterator[dict[str, Any]]:
        for item in decode(sys.stdin, kit_map):
            if item.get("kind") == "quarantine":
                yield item
            else:
                yield from inj.feed(item)
        yield from inj.flush()

    write_all(run(), sys.stdout)
    return 0


def read_envelopes(lines: Iterable[str]) -> Iterator[Any]:
    """JSON lines -> parsed objects; a line that is not JSON comes out as the raw string (the reader decides)."""
    for line in lines:
        line = line.strip()
        if line:
            try:
                yield json.loads(line)
            except ValueError:
                yield line


def run_correct() -> int:
    from kalis.pipeline import KalisPipeline

    corr = KalisPipeline(config.settings(), canonical_map(config.load_json("kit-map.json")))

    def run() -> Iterator[dict[str, Any]]:
        for env in read_envelopes(sys.stdin):
            yield from corr.feed(env)
        yield from corr.flush()

    write_all(run(), sys.stdout)
    return 0


def run_naive() -> int:
    from kalis.naive import NaivePipeline

    naive = NaivePipeline(config.settings(), canonical_map(config.load_json("kit-map.json")))

    def run() -> Iterator[dict[str, Any]]:
        for env in read_envelopes(sys.stdin):
            yield from naive.feed(env)
        yield from naive.flush()

    write_all(run(), sys.stdout)
    return 0
