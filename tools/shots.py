"""Browser check of the dashboard pages: WebKit iPhone 13, WebKit 320 px and Chromium 1280 px, light and dark.

    uv run --frozen --with playwright==1.58.0 python tools/shots.py --url http://127.0.0.1:8781 --out <folder>

Prints one JSON line per page and view: horizontal overflow (scrollWidth > clientWidth), console errors, file written.
Exit code 1 when any page overflows or logs a console error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGES = ["/", "/health", "/about", "/?lang=ms"]


def views(p):
    iphone = p.devices["iPhone 13"]
    return [
        ("webkit", "iphone13", {**iphone}),
        ("webkit", "w320", {"viewport": {"width": 320, "height": 640}, "device_scale_factor": 2, "is_mobile": True,
                            "has_touch": True}),
        ("chromium", "desktop", {"viewport": {"width": 1280, "height": 900}}),
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--extra", nargs="*", default=[], help="more paths, e.g. /device/T01")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    bad = 0
    with sync_playwright() as p:
        for engine, name, opts in views(p):
            browser = getattr(p, engine).launch()
            for scheme in ("light", "dark"):
                ctx = browser.new_context(**opts, color_scheme=scheme)
                for path in PAGES + args.extra:
                    page = ctx.new_page()
                    errors: list[str] = []
                    page.on("console", lambda m, e=errors: e.append(m.text) if m.type == "error" else None)
                    page.on("pageerror", lambda exc, e=errors: e.append(str(exc)))
                    page.goto(args.url + path, wait_until="load")
                    page.wait_for_timeout(1500)
                    page.evaluate("window.scrollTo(0, 400)")
                    sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                    page.evaluate("window.scrollTo(0, 0)")
                    slug = path.strip("/").replace("/", "-").replace("?", "-").replace("=", "") or "live"
                    file = out / f"kalis-{slug}-{name}-{scheme}.png"
                    page.screenshot(path=str(file), full_page=True)
                    ok = sw <= cw and not errors
                    bad += 0 if ok else 1
                    print(json.dumps({"page": path, "view": name, "scheme": scheme, "scrollWidth": sw,
                                      "clientWidth": cw, "errors": errors[:3], "file": file.name}))
                    page.close()
                ctx.close()
            browser.close()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
