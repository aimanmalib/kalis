"""Share card for link previews: the real dashboard at 1200 x 630 (Chromium, light), written to `static/og.png`.

    uv run --frozen --with playwright==1.58.0 python tools/og_image.py --url http://127.0.0.1:8781

Feed the dashboard first (tools/replay.py) so the card shows live numbers, not an empty map. The size limit comes
from link-preview clients (WhatsApp drops larger images); the run fails when the file is over it.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
LIMIT_BYTES = 300 * 1024


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", default=str(ROOT / "static" / "og.png"))
    ap.add_argument("--path", default="/")
    ap.add_argument("--anchor", default=".stage", help="element scrolled to the top of the card (the map and scores)")
    args = ap.parse_args()
    out = Path(args.out)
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
