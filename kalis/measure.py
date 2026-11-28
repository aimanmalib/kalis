"""The measurer (PRD 2.2, 4.7): naive and Kalis outputs scored against ground truth. ADR 0006.

Reference = the same geofence and trip engines run over the `kind=truth` records in event-time order. A geofence event
matches a reference event with the same device, site and type within `match_tolerance_s`; pairs are taken one to one,
closest first. Unmatched output = false alert (FP), unmatched reference = missed alert (FN), both per 100 reference events.

What is scored for each pipeline is what it finally stands by: every `final` decision that was not retracted afterwards.
For Kalis the provisional layer is scored too: a provisional announcement that matches no reference event is a provisional
false alert, and retracts are counted.

Only this module and `tools/` read `kind=truth` and `kind=label`; the pipelines never do.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable
from typing import Any

from kalis.geofence import GeofenceEngine, Site
from kalis.trips import TripEngine

SILENT_KINDS = ("dead_zone", "outage")


def reference(cfg: dict[str, Any], sites: list[Site], truth: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ground-truth events and trips: both engines over the clean records in event-time order."""
    recs = sorted(truth, key=lambda r: (int(r["ts_event"]), r["device_id"]))
    engines = (GeofenceEngine(cfg, sites, "truth", event_time=False), TripEngine(cfg, "truth", event_time=False))
    out: list[dict[str, Any]] = []
    for rec in recs:
        for eng in engines:
            out.extend(eng.add(rec, int(rec["ts_event"])))
    return out


def standing(envs: Iterable[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """Final decisions of one kind that were not retracted later, each as {device, ts_emit, **payload}."""
    final: dict[str, dict[str, Any]] = {}
    for env in envs:
        if env["kind"] != kind:
            continue
        p = env["payload"]
        if p["status"] == "final":
            final[p["id"]] = {"device": env["device_id"], "ts_emit": env["ts_emit"], **p}
        elif p["status"] == "retract":
            final.pop(p["id"], None)
    return list(final.values())


def announced(envs: Iterable[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """Every provisional announcement of one kind (the first thing a consumer was shown)."""
    return [{"device": e["device_id"], "ts_emit": e["ts_emit"], **e["payload"]}
            for e in envs if e["kind"] == kind and e["payload"]["status"] == "provisional"]


def match(out: list[dict[str, Any]], ref: list[dict[str, Any]], key: Callable[[dict[str, Any]], Any], ts: str,
          tol_ms: int) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], list[dict[str, Any]], list[dict[str, Any]]]:
    """One-to-one pairs within `tol_ms` with the same key, closest first -> (pairs, unmatched out, unmatched ref)."""
    by_key: dict[Any, list[int]] = defaultdict(list)
    for j, r in enumerate(ref):
        by_key[key(r)].append(j)
    cands = sorted((abs(o[ts] - ref[j][ts]), i, j) for i, o in enumerate(out) for j in by_key.get(key(o), ())
                   if abs(o[ts] - ref[j][ts]) <= tol_ms)
    used_o: set[int] = set()
    used_r: set[int] = set()
    pairs = []
    for _, i, j in cands:
        if i not in used_o and j not in used_r:
            used_o.add(i)
            used_r.add(j)
            pairs.append((out[i], ref[j]))
    return (pairs, [o for i, o in enumerate(out) if i not in used_o], [r for j, r in enumerate(ref) if j not in used_r])


def _event_key(e: dict[str, Any]) -> tuple[str, str, str]:
    return e["device"], e["site_id"], e["type"]


def _trip_key(t: dict[str, Any]) -> str:
    return t["device"]


def silent_spans(labels: Iterable[dict[str, Any]], gap_ms: int = 5000) -> dict[str, list[tuple[int, int]]]:
    """Per device, the true-time spans its records were held back (dead zone or outage), from the injector's labels."""
    held: dict[str, list[int]] = defaultdict(list)
    for lab in labels:
        if lab.get("copy", 0) == 0 and any(k in SILENT_KINDS for k in lab["kinds"]):
            held[lab["device_id"]].append(int(lab["ts_true"]))
    spans: dict[str, list[tuple[int, int]]] = {}
    for dev, times in held.items():
        times.sort()
        runs = [[times[0], times[0]]]
        for t in times[1:]:
            if t - runs[-1][1] > gap_ms:
                runs.append([t, t])
            else:
                runs[-1][1] = t
        spans[dev] = [(a, b) for a, b in runs]
    return spans


def duplicates_leaked(records: Iterable[dict[str, Any]]) -> int:
    """Output records that repeat one already let through (same device, sequence number and device timestamp)."""
    seen: set[tuple[Any, ...]] = set()
    dups = 0
    for env in records:
        p = env["payload"]
        k = (p["device_id"], p.get("seq"), p.get("ts_raw", p["ts_event"]), p["lat"], p["lon"])
        if k in seen:
            dups += 1
        seen.add(k)
    return dups


def _in_spans(spans: list[tuple[int, int]], ts: int) -> bool:
    return any(a <= ts <= b for a, b in spans)


def score(cfg: dict[str, Any], ref_envs: list[dict[str, Any]], out_envs: list[dict[str, Any]],
          labels: list[dict[str, Any]], since_ms: int | None = None, until_ms: int | None = None) -> dict[str, Any]:
    """Raw counts and samples for one pipeline over one run; `summarise` turns them into the PRD 2.2 numbers.

    A finished run passes neither bound. A run still going (the live dashboard, ADR 0020) passes `since_ms`, the start
    of its rolling window: alerts within one match tolerance of that edge may have lost their partner to the window and
    are not counted as false or missed. It also passes `until_ms`, the finality horizon: a reference event newer than
    that is not "missed" yet but `awaiting` (no pipeline could have confirmed it), the same rule for both pipelines.
    """
    tol = int(cfg["match_tolerance_s"] * 1000)
    ref_ev, ref_tr = standing(ref_envs, "event"), standing(ref_envs, "trip")
    ev, tr = standing(out_envs, "event"), standing(out_envs, "trip")
    pairs, fp, fn = match(ev, ref_ev, _event_key, "ts_event", tol)
    if since_ms is not None:
        fp = [o for o in fp if o["ts_event"] >= since_ms + tol]
        fn = [r for r in fn if r["ts_event"] >= since_ms + tol]
    awaiting = [r for r in fn if until_ms is not None and r["ts_event"] > until_ms]
    fn = [r for r in fn if until_ms is None or r["ts_event"] <= until_ms]
    prov = announced(out_envs, "event")
    prov_fp = sum(1 for p in prov if not any(abs(p["ts_event"] - r["ts_event"]) <= tol
                                             for r in ref_ev if _event_key(r) == _event_key(p)))
    first_seen: dict[str, int] = {}
    for p in prov:
        for r in ref_ev:
            if _event_key(r) == _event_key(p) and abs(p["ts_event"] - r["ts_event"]) <= tol:
                first_seen[r["id"]] = min(first_seen.get(r["id"], p["ts_emit"]), p["ts_emit"])
    trip_pairs, trip_fp, trip_fn = match(tr, ref_tr, _trip_key, "ts_start", tol)
    spans = silent_spans(labels)
    retracts = [e for e in out_envs if e["kind"] == "event" and e["payload"]["status"] == "retract"]
    return {
        "ref_events": len(ref_ev), "events": len(ev), "fp": len(fp), "fn": len(fn),
        "time_err_s": [abs(o["ts_event"] - r["ts_event"]) / 1000.0 for o, r in pairs],
        "lat_final_s": [(o["ts_emit"] - r["ts_event"]) / 1000.0 for o, r in pairs],
        "lat_prov_s": [(first_seen[r["id"]] - r["ts_event"]) / 1000.0 for r in ref_ev if r["id"] in first_seen]
        if prov else [(o["ts_emit"] - r["ts_event"]) / 1000.0 for o, r in pairs],
        "prov_announced": len(prov), "prov_fp": prov_fp, "retracts": len(retracts),
        "exit_in_silence": sum(1 for e in fp if e["type"] == "EXIT" and _in_spans(spans.get(e["device"], []), e["ts_event"])),
        "ref_trips": len(ref_tr), "trips": len(tr),
        "trip_abs_err_m": sum(abs(o["distance_m"] - r["distance_m"]) for o, r in trip_pairs)
        + sum(r["distance_m"] for r in trip_fn) + sum(o["distance_m"] for o in trip_fp),
        "trip_ref_m": sum(r["distance_m"] for r in ref_tr),
        "dup_leaked": duplicates_leaked(e for e in out_envs if e["kind"] == "record"),
        **({"awaiting": len(awaiting)} if until_ms is not None else {}),
    }


def percentile(xs: list[float], q: float) -> float | None:
    """Nearest-rank percentile; None for an empty sample."""
    if not xs:
        return None
    s = sorted(xs)
    return s[max(0, min(len(s) - 1, int(-(-q * len(s) // 100)) - 1))]


def summarise(raws: list[dict[str, Any]]) -> dict[str, Any]:
    """Pool raw scores over runs (seeds): rates from summed counts, medians and percentiles from pooled samples."""
    tot = {k: sum(r[k] for r in raws) for k in raws[0] if not isinstance(raws[0][k], list)}
    pool = {k: [x for r in raws for x in r[k]] for k in raws[0] if isinstance(raws[0][k], list)}
    per100 = 100.0 / max(tot["ref_events"], 1)
    return {
        **{k: tot[k] for k in ("ref_events", "events", "fp", "fn", "prov_announced", "prov_fp", "retracts",
                               "exit_in_silence", "ref_trips", "trips", "dup_leaked")},
        "fp_per_100": round(tot["fp"] * per100, 2), "fn_per_100": round(tot["fn"] * per100, 2),
        "prov_fp_per_100": round(tot["prov_fp"] * per100, 2),
        "median_err_s": None if not pool["time_err_s"] else round(statistics.median(pool["time_err_s"]), 2),
        "trip_dist_err_pct": round(100.0 * tot["trip_abs_err_m"] / max(tot["trip_ref_m"], 1.0), 2),
        **{f"{name}_p{q}": percentile(pool[f"{name}_s"], q) for name in ("lat_prov", "lat_final") for q in (50, 95)},
    }


def run_seed(seed: int, scenario: dict[str, Any], cfg: dict[str, Any], sites_geojson: dict[str, Any],
             routes: list[dict[str, Any]], canonical: dict[str, Any]) -> dict[str, Any]:
    """One offline run: generator -> injector -> (naive, Kalis) on the disturbed records only, scored against truth."""
    from kalis.generator import generate
    from kalis.geofence import load_sites
    from kalis.inject import inject, pick_dead_zones
    from kalis.naive import NaivePipeline
    from kalis.pipeline import KalisPipeline

    truth, labels, records = [], [], []
    for env in inject(generate(seed, scenario, routes), seed, scenario, pick_dead_zones(seed, scenario, routes)):
        {"truth": truth, "label": labels, "record": records}[env["kind"]].append(env)
    labels_p = [e["payload"] for e in labels]
    ref = reference(cfg, load_sites(sites_geojson), (e["payload"] for e in truth))
    result: dict[str, Any] = {"seed": seed, "truth": len(truth), "records": len(records),
                              "injected_dups": sum(1 for p in labels_p if p.get("copy", 0) > 0),
                              "held": sum(1 for p in labels_p if p.get("copy", 0) == 0
                                          and any(k in SILENT_KINDS for k in p["kinds"]))}
    for name, pipe in (("naive", NaivePipeline(cfg, canonical, sites_geojson)),
                       ("kalis", KalisPipeline(cfg, canonical, sites_geojson))):
        out: list[dict[str, Any]] = []
        for env in records:  # the Split utility routes only kind=record to the pipelines (PRD 4.8)
            out.extend(pipe.feed(env))
        out.extend(pipe.flush())
        result[name] = score(cfg, ref, out, labels_p)
    return result


LIVE_HEADING = "## Live run"


def splice_live(markdown: str, section: str | None) -> str:
    """Replace the live-run section (from `LIVE_HEADING` to the end) of a MEASURED.md text; None keeps the text as is.
    The offline tool regenerates everything above it, the live tool only this section, so neither erases the other."""
    if section is None:
        return markdown
    at = markdown.find("\n" + LIVE_HEADING)
    head = markdown if at < 0 else markdown[:at]
    return head.rstrip("\n") + "\n\n" + section.strip("\n") + "\n"


def live_section(markdown: str) -> str | None:
    at = markdown.find("\n" + LIVE_HEADING)
    return None if at < 0 else markdown[at + 1:]
