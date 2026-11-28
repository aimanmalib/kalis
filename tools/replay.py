"""Offline replay into a running dashboard: one seed through generator -> injector -> (naive, Kalis), posted to
`/ingest/<token>/{kalis|naive|truth}` in processing-time order. Labelled "offline replay" wherever it is shown.

    KALIS_INGEST_TOKEN=... uv run --frozen python tools/replay.py --url http://127.0.0.1:8080 --seed 1 --upto 0.5

`--upto` stops after that share of the run (a mid-run view); `--pace` sleeps between posts (0 = as fast as possible).
The token is read from the environment only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kalis import config  # noqa: E402
from kalis.generator import generate, load_routes  # noqa: E402
from kalis.inject import inject, pick_dead_zones  # noqa: E402
from kalis.naive import NaivePipeline  # noqa: E402
from kalis.pipeline import KalisPipeline  # noqa: E402
from kalis.stream import canonical_map  # noqa: E402


def build(seed: int) -> list[tuple[int, str, dict[str, Any]]]:
    """(order key, stream, envelope) for the whole run, sorted by the time each would leave its transform."""
    scenario, cfg = config.load_json("scenario.json"), config.settings()
    sites, routes = config.load_json("geofences.geojson"), load_routes()
    canonical = canonical_map(config.load_json("kit-map.json"))
    pipes = {"naive": NaivePipeline(cfg, canonical, sites), "kalis": KalisPipeline(cfg, canonical, sites)}
    out: list[tuple[int, str, dict[str, Any]]] = []
    for env in inject(generate(seed, scenario, routes), seed, scenario, pick_dead_zones(seed, scenario, routes)):
        if env["kind"] != "record":
            out.append((env["ts_emit"], "truth", env))
            continue
        for name, pipe in pipes.items():
            out.extend((e["ts_emit"], name, e) for e in pipe.feed(env))
    for name, pipe in pipes.items():
        out.extend((e["ts_emit"], name, e) for e in pipe.flush())
    out.sort(key=lambda x: x[0])
    return out


def post(url: str, token: str, stream: str, envs: list[dict[str, Any]]) -> None:
    body = "\n".join(json.dumps(e, separators=(",", ":")) for e in envs).encode()
    req = urllib.request.Request(f"{url}/ingest/{token}/{stream}", data=body, method="POST",
                                 headers={"Content-Type": "application/x-ndjson"})
    for _ in range(30):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp.read()
            return
        except urllib.error.HTTPError as err:
            if err.code != 429:
                raise
            time.sleep(1.0)  # the dashboard's per-token rate limit
    raise RuntimeError("replay: still rate limited after 30 tries")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--upto", type=float, default=1.0)
    ap.add_argument("--batch", type=int, default=400)
    ap.add_argument("--pace", type=float, default=0.0)
    args = ap.parse_args()
    token = os.environ.get("KALIS_INGEST_TOKEN", "").strip()
    if not token:
        print("replay: set KALIS_INGEST_TOKEN", file=sys.stderr)
        return 2
    items = build(args.seed)
    items = items[: int(len(items) * max(0.0, min(1.0, args.upto)))]
    sent = {"kalis": 0, "naive": 0, "truth": 0}
    buf: dict[str, list[dict[str, Any]]] = {k: [] for k in sent}
    for _, stream, env in items:
        buf[stream].append(env)
        if len(buf[stream]) >= args.batch:
            post(args.url, token, stream, buf[stream])
            sent[stream] += len(buf[stream])
            buf[stream] = []
            if args.pace:
                time.sleep(args.pace)
    for stream, envs in buf.items():
        if envs:
            post(args.url, token, stream, envs)
            sent[stream] += len(envs)
    print(json.dumps({"seed": args.seed, "upto": args.upto, "sent": sent}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
