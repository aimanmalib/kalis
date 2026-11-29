"""Real input records for the video's input scene: the first duplicate and the first record that lands > 3 min late.

Runs the generator and the inject transform offline on seed 1 (the same code the Condense blocks run) and prints the rows
the video shows, so the text in video/filem.json can be checked against the code. Usage: uv run --frozen python tools/video_records.py
"""
import datetime as dt
import json

from kalis import config, generator, inject

LATE_MS = 180_000
TZ = dt.timezone(dt.timedelta(hours=5, minutes=30))  # the routes are in Bengaluru


def _hms(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, TZ).strftime("%H:%M:%S")


def pick(seed: int = 1) -> dict:
    sc = config.load_json("scenario.json")
    zones = inject.pick_dead_zones(seed, sc, generator.load_routes())
    seen: dict = {}
    dup = late = None
    for r in inject.inject(generator.generate(seed, sc), seed, sc, zones):
        if r.get("kind") != "record":
            continue
        key = (r["device_id"], r["payload"].get("seq"))
        if key in seen and dup is None:
            dup = (seen[key], r)
        seen.setdefault(key, r)
        if late is None and r["ts_emit"] - r["ts_event"] > LATE_MS:
            late = r
        if dup and late:
            break
    rows = [dup[0], dup[1], late]
    return {"rows": [{"device": r["device_id"], "seq": r["payload"]["seq"], "event": _hms(r["ts_event"]),
                      "arrived": _hms(r["ts_emit"]), "late_s": round((r["ts_emit"] - r["ts_event"]) / 1000)} for r in rows]}


if __name__ == "__main__":
    print(json.dumps(pick(), indent=1))
