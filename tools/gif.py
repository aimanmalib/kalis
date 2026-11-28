"""README GIF of the live dashboard: a fixed number of frames of the top of `/` in Chromium, assembled into one GIF.

    uv run --frozen --with playwright==1.58.0 --with pillow python tools/gif.py --url https://kalis.sasateguh.com \
        --out docs/images/dashboard.gif

Frames are taken while the page receives the live stream, so trucks move between frames. Nothing on the page is changed.
Prints one JSON line (frames, bytes, size); exit code 1 when the file is larger than `--max-kb`.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright


def frames(url: str, n: int, every_ms: int, width: int, height: int, scheme: str, skip_px: int) -> list[Image.Image]:
    out = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height}, color_scheme=scheme)
        page.goto(url, wait_until="load")
        page.evaluate(f"window.scrollTo(0, {skip_px})")
        page.wait_for_timeout(3000)
        for _ in range(n):
            out.append(Image.open(io.BytesIO(page.screenshot())).convert("RGB"))
            page.wait_for_timeout(every_ms)
        browser.close()
    return out


def assemble(shots: list[Image.Image], target_w: int, every_ms: int, path: Path) -> int:
    h = round(shots[0].height * target_w / shots[0].width)
    small = [s.resize((target_w, h), Image.LANCZOS) for s in shots]
    palette = small[0].quantize(colors=96, method=Image.Quantize.MEDIANCUT)
    quant = [s.quantize(palette=palette, dither=Image.Dither.NONE) for s in small]
    path.parent.mkdir(parents=True, exist_ok=True)
    quant[0].save(path, save_all=True, append_images=quant[1:], duration=every_ms, loop=0, optimize=True)
    return path.stat().st_size


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--frames", type=int, default=24)
    ap.add_argument("--every-ms", type=int, default=500)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=800)
    ap.add_argument("--skip-px", type=int, default=500, help="scroll past the headline so the map and panels fill the frame")
    ap.add_argument("--gif-width", type=int, default=800)
    ap.add_argument("--scheme", default="dark")
    ap.add_argument("--max-kb", type=int, default=6000)
    a = ap.parse_args()
    shots = frames(a.url, a.frames, a.every_ms, a.width, a.height, a.scheme, a.skip_px)
    size = assemble(shots, a.gif_width, a.every_ms, a.out)
    print(json.dumps({"frames": len(shots), "bytes": size, "size": [a.gif_width, round(a.height * a.gif_width / a.width)],
                      "file": str(a.out)}))
    return 1 if size > a.max_kb * 1024 else 0


if __name__ == "__main__":
    sys.exit(main())
