"""README GIF of the Try it page: the outage slider moves from 0 to 6 minutes, then the backlog is shuffled.
    uv run --frozen --with playwright==1.58.0 --with pillow python tools/try_gif.py --url https://kalis.sasateguh.com/try \
        --out docs/images/try.gif
Each frame is taken after the page has drawn the answer the server sent for that setting (the script waits for the
/api/try response, then for the page to render it). Nothing is drawn or edited by hand. Prints one JSON line (frames,
bytes, size); exit code 1 when the file is larger than `--max-kb`.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

HOLD_MS, STEP_MS, END_MS = 1400, 380, 2600


def head(page) -> str:
    return page.text_content("[data-head]") or ""


def settle(page, before: str | None = None) -> None:
    """Wait until the verdict line is filled (and, when given, different from `before`), then one paint."""
    for _ in range(200):
        h = head(page)
        if "…" not in h and h and (before is None or h != before):
            break
        page.wait_for_timeout(50)
    page.wait_for_timeout(250)


def shot(page) -> Image.Image:
    return Image.open(io.BytesIO(page.screenshot())).convert("RGB")


def frames(url: str, width: int, height: int, scheme: str, last_s: int, step_s: int) -> list[tuple[Image.Image, int]]:
    out: list[tuple[Image.Image, int]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height}, color_scheme=scheme)
        page.goto(f"{url}?outage_s=0&lang=en", wait_until="load")
        settle(page)
        page.evaluate("document.querySelector('.try-form').scrollIntoView({block: 'start'}); window.scrollBy(0, -16)")
        page.wait_for_timeout(300)
        out.append((shot(page), HOLD_MS))
        for secs in range(step_s, last_s + 1, step_s):
            with page.expect_response(lambda r, s=secs: "/api/try" in r.url and f"outage_s={s}&" in r.url):
                page.evaluate(f"(() => {{ const r = document.querySelector('#outage'); r.value = '{secs}';"
                              " r.dispatchEvent(new Event('input', {bubbles: true})); })()")
            settle(page)
            out.append((shot(page), STEP_MS if secs < last_s else END_MS))
        with page.expect_response(lambda r: "/api/try" in r.url and "shuffle=1" in r.url):
            page.check("input[name=shuffle]")
        settle(page)
        out.append((shot(page), END_MS))
        browser.close()
    return out


def assemble(shots: list[tuple[Image.Image, int]], target_w: int, path: Path) -> int:
    h = round(shots[0][0].height * target_w / shots[0][0].width)
    small = [s.resize((target_w, h), Image.LANCZOS) for s, _ in shots]
    sheet = Image.new("RGB", (target_w, h * 2))  # palette from the first and the last frame: calm and alarmed colours
    sheet.paste(small[0], (0, 0))
    sheet.paste(small[-1], (0, h))
    palette = sheet.quantize(colors=128, method=Image.Quantize.MEDIANCUT)
    quant = [s.quantize(palette=palette, dither=Image.Dither.NONE) for s in small]
    path.parent.mkdir(parents=True, exist_ok=True)
    quant[0].save(path, save_all=True, append_images=quant[1:], duration=[d for _, d in shots], loop=0, optimize=True)
    return path.stat().st_size


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="https://kalis.sasateguh.com/try")
    ap.add_argument("--out", type=Path, default=Path("docs/images/try.gif"))
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=960)
    ap.add_argument("--gif-width", type=int, default=800)
    ap.add_argument("--scheme", default="light")
    ap.add_argument("--last-s", type=int, default=360)
    ap.add_argument("--step-s", type=int, default=30)
    ap.add_argument("--max-kb", type=int, default=4000)
    a = ap.parse_args()
    shots = frames(a.url, a.width, a.height, a.scheme, a.last_s, a.step_s)
    size = assemble(shots, a.gif_width, a.out)
    print(json.dumps({"frames": len(shots), "bytes": size, "size": [a.gif_width, round(a.height * a.gif_width / a.width)],
                      "file": str(a.out)}))
    return 1 if size > a.max_kb * 1024 else 0


if __name__ == "__main__":
    sys.exit(main())
