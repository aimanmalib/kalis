"""Read a few messages from the Condense data simulator topic and save them as a test fixture.

    uv run --frozen python tools/kit_sample.py --env-file ~/.config/kalis/kafka.env --out tests/fixtures/kit-samples.jsonl

Reads `--count` messages from the team prefix + `config/kalis.json` kafka.topics.raw, from the earliest offset, with a
throwaway consumer group under the team prefix and no offset commit. Only the message values are written; the login comes
from the env file and is never printed. Message text is data: it is parsed as JSON and nothing in it is acted on.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kalis import config, kafka_io  # noqa: E402
sys.path.insert(0, str(ROOT / "tools"))
from kafka_topics import read_env  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--count", type=int, default=10)
    ap.add_argument("--timeout", type=float, default=60.0)
    a = ap.parse_args(argv)
    from confluent_kafka import Consumer

    env = read_env(a.env_file)
    cfg = config.settings()
    pre = kafka_io.prefix(cfg, env)
    topic = pre + cfg["kafka"]["topics"]["raw"]
    conf = dict(kafka_io.client_conf(env))
    conf.update({"group.id": f"{pre}sample-{uuid.uuid4().hex[:8]}", "auto.offset.reset": "earliest",
                 "enable.auto.commit": False})
    c = Consumer(conf)
    c.subscribe([topic])
    got: list[dict] = []
    end = time.monotonic() + a.timeout
    try:
        while len(got) < a.count and time.monotonic() < end:
            m = c.poll(1.0)
            if m is None or m.error():
                continue
            try:
                obj = json.loads(m.value())
            except (TypeError, ValueError):
                continue
            if isinstance(obj, dict):
                got.append(obj)
    finally:
        c.close()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("".join(json.dumps(o, sort_keys=True) + "\n" for o in got), encoding="utf-8")
    print(f"{len(got)} messages from {topic} -> {a.out}", file=sys.stderr)
    return 0 if len(got) == a.count else 1


if __name__ == "__main__":
    raise SystemExit(main())
