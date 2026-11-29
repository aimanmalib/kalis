"""Browser check of the dashboard pages: WebKit iPhone 13, WebKit 320 px and Chromium 1280 px, light and dark.

    uv run --frozen --with playwright==1.58.0 python tools/shots.py --url http://127.0.0.1:8781 --out <folder>

Prints one JSON line per page and view: horizontal overflow (scrollWidth > clientWidth), console errors, truck dots
painted over a site name, filter buttons wrapped onto two lines, file written.
Exit code 1 when any of those is non-zero.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGES = ["/", "/try", "/health", "/about", "/?lang=ms"]


def views(p):
    iphone = p.devices["iPhone 13"]
    return [
        ("webkit", "iphone13", {**iphone}),
        ("webkit", "w320", {"viewport": {"width": 320, "height": 640}, "device_scale_factor": 2, "is_mobile": True,
                            "has_touch": True}),
        ("chromium", "desktop", {"viewport": {"width": 1280, "height": 900}}),
        ("webkit", "desktop1440", {"viewport": {"width": 1440, "height": 900}}),
    ]


# A truck dot covers a site name when their boxes meet and the dot is painted later (later in document order).
COVERED = """() => {
  const names = [...document.querySelectorAll("text[data-label=site]")].filter((n) => getComputedStyle(n).display !== "none");
  const dots = [...document.querySelectorAll(".veh-kalis, .veh-naive, .veh-truth")]
    .filter((d) => getComputedStyle(d).visibility !== "hidden");
  const meet = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  let touching = 0, covered = 0;
  for (const n of names) for (const d of dots) {
    if (!meet(n.getBoundingClientRect(), d.getBoundingClientRect())) continue;
    touching += 1;
    if (n.compareDocumentPosition(d) & Node.DOCUMENT_POSITION_FOLLOWING) covered += 1;
  }
  return [names.length, touching, covered];
}"""
# A filter button label wraps when its visible text has more than one line box.
WRAPPED = """() => [...document.querySelectorAll(".seg button")].filter((b) => {
  const r = document.createRange();
  r.selectNodeContents(b);
  return new Set([...r.getClientRects()].filter((q) => q.width > 0).map((q) => Math.round(q.top))).size > 1;
}).length"""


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
                    names, touching, covered = page.evaluate(COVERED)
                    wrapped = page.evaluate(WRAPPED)
                    ok = sw <= cw and not errors and not covered and not wrapped
                    bad += 0 if ok else 1
                    print(json.dumps({"page": path, "view": name, "scheme": scheme, "scrollWidth": sw,
                                      "clientWidth": cw, "errors": errors[:3], "site_names": names, "dot_meets_name": touching,
                                      "dot_covers_name": covered, "filter_wrapped": wrapped, "file": file.name}))
                    page.close()
                ctx.close()
            browser.close()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
