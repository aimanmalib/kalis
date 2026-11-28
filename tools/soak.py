"""Soak test for the live run (ADR 0018): hours of the endless generator through injector, Kalis and naive, in one process.

The dashboard (`MODE=web` LiveState) is fed what the relays would post: truth and labels on `truth`, each pipeline's output on
its own stream. Its windows run at `web_window_max_envelopes` from `config/soak.json` (smaller than live, so the caps are
reached inside the first half and a missing cap shows as growth); the duplicate-key cap is the live value (ADR 0019).

Run: `uv run --frozen python tools/soak.py` (settings in `config/soak.json`) -> `docs/soak.json`, exit 1 when a check fails.
No Kafka and no pacing: records go through as fast as the host allows, which is far above the live `pace_x` (the effective
pace is reported). After every simulated hour it records the retained size of each role's state (`deep_size`, the objects
reachable from the role) and the process RSS, and scores that hour against the truth stream with the offline measurer.

Records keep flowing for a margin past the last hour (finality plus lateness plus ten minutes), so every scored hour has its
late finals. The effective pace counts pipeline time only, not the hourly sampling.

Checks: the largest state of each role in the second half is within `memory_tolerance_pct` of its largest in the first half
(a point sample of the injector swings with outage backlogs, so peaks are compared, not two samples), and Kalis's false and
missed alerts per 100 reference events in the second half are no worse than in the first half plus `metric_tolerance_per_100`.
"""

from __future__ import annotations

import argparse
import gc
import json
import sys
import time
import types
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kalis import config  # noqa: E402
from kalis.generator import generate, load_routes, start_ms  # noqa: E402
from kalis.geofence import GeofenceEngine, load_sites  # noqa: E402
from kalis.inject import Injector, pick_dead_zones  # noqa: E402
from kalis.measure import score, summarise  # noqa: E402
from kalis.naive import NaivePipeline  # noqa: E402
from kalis.pipeline import KalisPipeline  # noqa: E402
from kalis.stream import canonical_map  # noqa: E402
from kalis.trips import TripEngine  # noqa: E402
from kalis.web.state import LiveState  # noqa: E402

HOUR_MS = 3_600_000
SKIP = (type, types.ModuleType, types.FunctionType, types.BuiltinFunctionType, types.MethodType, types.CodeType)


def deep_size(root: Any, shared: set[int]) -> int:
    """Bytes of every object reachable from `root`, not counting `shared` ids (config both roles hold) or code."""
    seen, stack, total = set(shared), [root], 0
    while stack:
        obj = stack.pop()
        if id(obj) in seen or isinstance(obj, SKIP):
            continue
        seen.add(id(obj))
        total += sys.getsizeof(obj)
        stack.extend(gc.get_referents(obj))
    return total


def rss_kb() -> int:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return 0


class Bins:
    """Event, trip and label envelopes grouped by the simulated hour they are about; an hour is dropped once scored."""

    def __init__(self, t0: int):
        self.t0 = t0
        self.envs: dict[int, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        self.hour_of: dict[str, int] = {}

    def hour(self, ts: int) -> int:
        return max(0, (int(ts) - self.t0) // HOUR_MS)

    def add(self, side: str, env: dict[str, Any]) -> None:
        if env["kind"] == "label":
            p = env["payload"]
            self.envs[self.hour(p["ts_true"])][side].append(p)
            return
        if env["kind"] not in ("event", "trip"):
            return
        p = env["payload"]
        h = self.hour_of.setdefault(p["id"], self.hour(p.get("ts_event", p.get("ts_start", self.t0))))
        self.envs[h][side].append(env)

    def pop(self, h: int) -> dict[str, list[dict[str, Any]]]:
        got = self.envs.pop(h, {})
        self.hour_of = {k: v for k, v in self.hour_of.items() if v > h}
        return got


def soak(seed: int, hours: float, web_window: int) -> dict[str, Any]:
    sc, cfg = config.load_json("scenario.json"), config.settings()
    web_cfg = {**config.load_json("web.json"), "window_max_envelopes": web_window}
    routes, geo = load_routes(), config.load_json("geofences.geojson")
    canonical = canonical_map(config.load_json("kit-map.json"))
    inj = Injector(seed, sc, pick_dead_zones(seed, sc, routes))
    web = LiveState(web_cfg, cfg, geo, clock=lambda: 0)
    roles = {"inject": inj, "kalis": KalisPipeline(cfg, canonical, geo), "naive": NaivePipeline(cfg, canonical, geo),
             "web": web}
    ref = (GeofenceEngine(cfg, load_sites(geo), "truth", event_time=False), TripEngine(cfg, "truth", event_time=False))
    shared = {id(cfg), id(sc), id(geo), id(canonical), id(routes)}
    margin_ms = int((cfg["finality_s"] + cfg["allowed_lateness_s"]) * 1000) + 600_000
    t0 = start_ms(sc)
    end = t0 + int(hours) * HOUR_MS + margin_ms
    bins, rows, records, wall0, sampling = Bins(t0), [], 0, time.monotonic(), 0.0

    def sample(h: int) -> None:
        nonlocal sampling
        began = time.monotonic()
        gc.collect()
        got = bins.pop(h)
        row = {"hour": h + 1, "rss_kb": rss_kb(), "records": records,
               "state_bytes": {name: deep_size(obj, shared) for name, obj in roles.items()}}
        if got.get("truth_ref"):
            for name in ("kalis", "naive"):
                s = summarise([score(cfg, got.get("truth_ref", []), got.get(name, []), got.get("labels", []))])
                row[name] = {k: s[k] for k in ("ref_events", "fp", "fn", "fp_per_100", "fn_per_100", "exit_in_silence",
                                               "trip_dist_err_pct")}
        rows.append(row)
        sampling += time.monotonic() - began

    scored = 0
    for rec in generate(seed, sc, routes, endless=True):
        if rec["ts_event"] >= end:
            break
        envs = inj.feed(rec)
        web.add("truth", [e for e in envs if e["kind"] in ("truth", "label")])
        for env in envs:
            if env["kind"] == "truth":
                for eng in ref:
                    for out in eng.add(env["payload"], int(env["payload"]["ts_event"])):
                        bins.add("truth_ref", out)
            elif env["kind"] == "label":
                bins.add("labels", env)
            else:
                records += 1
                for name in ("kalis", "naive"):
                    outs = roles[name].feed(env)
                    web.add(name, outs)
                    for out in outs:
                        bins.add(name, out)
        while scored < int(hours) and rec["ts_event"] >= t0 + (scored + 1) * HOUR_MS + margin_ms:
            sample(scored)
            scored += 1
    while scored < int(hours):  # the record that reached `end` stopped the loop before the last hour was taken
        sample(scored)
        scored += 1
    busy_s = time.monotonic() - wall0 - sampling
    return {"seed": seed, "hours": int(hours), "margin_s": margin_ms // 1000, "pipeline_s": round(busy_s, 1),
            "web_window_max_envelopes": web_window, "web_dup_keys_max": web_cfg["dup_keys_max"],
            "sampling_s": round(sampling, 1), "effective_pace_x": round((end - t0) / 1000 / max(busy_s, 1e-9), 1),
            "rows": rows}


def checks(result: dict[str, Any], limits: dict[str, Any]) -> list[str]:
    """Failed checks as sentences; an empty list means the soak passed."""
    rows, failed = result["rows"], []
    half = len(rows) // 2
    for name in rows[0]["state_bytes"]:
        early = max(r["state_bytes"][name] for r in rows[:half])
        late = max(r["state_bytes"][name] for r in rows[half:])
        growth = 100.0 * (late - early) / max(early, 1)
        if growth > limits["memory_tolerance_pct"]:
            failed.append(f"{name} state peak grew {growth:.1f} % (first half {early} B, second half {late} B)")
    for key in ("fp", "fn"):
        def rate(part: list[dict[str, Any]]) -> float:
            ref = sum(r["kalis"]["ref_events"] for r in part if "kalis" in r)
            return 100.0 * sum(r["kalis"][key] for r in part if "kalis" in r) / max(ref, 1)
        a, b = rate(rows[:half]), rate(rows[half:])
        if b > a + limits["metric_tolerance_per_100"]:
            failed.append(f"Kalis {key} per 100 rose from {a:.2f} (first half) to {b:.2f} (second half)")
    return failed


def main(argv: list[str] | None = None) -> int:
    limits = config.load_json("soak.json")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=limits["seed"])
    ap.add_argument("--hours", type=float, default=limits["hours"])
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "soak.json")
    args = ap.parse_args(argv)
    result = soak(args.seed, args.hours, int(limits["web_window_max_envelopes"]))
    result["failed"] = checks(result, limits)
    args.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for row in result["rows"]:
        k = row.get("kalis", {})
        print(f"hour {row['hour']}: rss {row['rss_kb']} kB, state {row['state_bytes']}, kalis fp {k.get('fp')} fn {k.get('fn')}")
    print(f"effective pace x{result['effective_pace_x']}; " + ("PASS" if not result["failed"] else "; ".join(result["failed"])))
    return 1 if result["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
