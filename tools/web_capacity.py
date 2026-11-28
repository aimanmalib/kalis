"""Dashboard memory at its caps (ADR 0019): fill every window of LiveState to its configured cap, then measure the process.

Run: `uv run --frozen python tools/web_capacity.py <snapshot.json>` with a snapshot the live dashboard wrote
(`kalis-state.json`). Elements of the snapshot are copied round-robin until each window (`window_max_envelopes`) and each
duplicate-key LRU (`dup_keys_max`) is full; then the scoreboard is recomputed and a snapshot saved, the two steps that
allocate the most. Prints RSS after filling, the peak RSS (VmHWM) and the RSS after one more full window of input, which must
not grow because every structure is already at its cap. Reads `config/web.json`; writes only into a temporary folder.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kalis import config  # noqa: E402
from kalis.web.state import PIPES, LiveState  # noqa: E402


def proc_kb(field: str) -> int:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(field + ":"):
            return int(line.split()[1])
    return 0


def fill(st: LiveState, snap: dict, rounds: int) -> None:
    cap = int(st.web["window_max_envelopes"])
    pools = [(st.ref, snap["ref"]), (st.labels, snap["labels"])] + [(st.scored[p], snap["scored"][p]) for p in PIPES]
    for _ in range(rounds):
        for window, pool in pools:
            for i in range(cap):
                window.append(json.loads(json.dumps(pool[i % len(pool)])))
        for p in PIPES:
            for i in range(int(st.web["dup_keys_max"])):
                st.dup_keys[p][(f"truck-{i % 20:02d}", i + len(st.dup_keys[p]), i, 12.9 + i * 1e-6, 77.6)] = None
                if len(st.dup_keys[p]) > st.dup_keys_max:
                    st.dup_keys[p].popitem(last=False)


def main(argv: list[str]) -> int:
    snap = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    web = config.load_json("web.json")
    st = LiveState(web, config.settings(), config.load_json("geofences.geojson"), clock=lambda: 0)
    st.counts["truth"] = 1
    fill(st, snap, 1)
    filled = proc_kb("VmRSS")
    st.metrics(force=True)
    with tempfile.TemporaryDirectory() as tmp:
        size = st.save(Path(tmp)).stat().st_size
    fill(st, snap, 1)
    st.metrics(force=True)
    after = proc_kb("VmRSS")
    print(json.dumps({"window_max_envelopes": web["window_max_envelopes"], "dup_keys_max": web["dup_keys_max"],
                      "rss_filled_kb": filled, "rss_after_second_window_kb": after, "peak_kb": proc_kb("VmHWM"),
                      "snapshot_bytes": size}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
