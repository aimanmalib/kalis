"""Share card for link previews: the real dashboard at 1200 x 630 (Chromium, light), written to `static/og.png`.

    uv run --frozen --with playwright==1.58.0 python tools/og_image.py --url http://127.0.0.1:8781

Run it against a dashboard that has received nothing: the card shows the real page (map, panels, legend) with no
numbers. Numbers from an offline replay are not reviewed figures (`docs/MEASURED.md` is the only source of public
numbers), so the run refuses when `/api/state` reports any record. The size limit comes from link-preview clients
(WhatsApp drops larger images); the run fails when the file is over it.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT_BYTES = 300 * 1024


def fed_streams(state: dict) -> list[str]:
    """Streams that already hold data; the card must be made before any replay so it carries no unreviewed number."""
    streams = [s for s, n in (state.get("counts") or {}).items() if n]
    if state.get("feed") or state.get("vehicles"):
        streams.append("feed")
    return sorted(set(streams))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", default=str(ROOT / "static" / "og.png"))
    ap.add_argument("--path", default="/")
    ap.add_argument("--anchor", default=".stage", help="element scrolled to the top of the card (the map and scores)")
    args = ap.parse_args()
    out = Path(args.out)
    with urllib.request.urlopen(args.url + "/api/state", timeout=10) as r:
        fed = fed_streams(json.load(r))
    if fed:
        print(f"refusing: the dashboard already holds data ({', '.join(fed)}); start it empty", file=sys.stderr)
        return 2
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1, color_scheme="light")
        page.goto(args.url + args.path, wait_until="load")
        page.wait_for_timeout(2500)
        page.evaluate("(sel) => { const el = document.querySelector(sel); if (el) window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 16); }", args.anchor)
        page.wait_for_timeout(300)
        page.screenshot(path=str(out), full_page=False)
        browser.close()
    size = out.stat().st_size
    print(f"{out} {size} bytes")
    return 0 if size <= LIMIT_BYTES else 1


if __name__ == "__main__":
    sys.exit(main())
