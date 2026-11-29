"""Deck images sized for the deck engine's figure slot (46 % of the 1664 px content width, about 765 px at 1920).

    uv run --frozen --with pillow python tools/deck_img.py

Writes two files next to `deck/kandungan.json`:
- `deck/img/seni-bina.svg`: the five blocks in the Condense workspace and the dashboard on our host, dark deck palette, drawn at 1:1 for the slot, so the
  smallest text stays 24 px at 1920. Fonts are embedded (an SVG inside <img> cannot load outside files).
- `deck/img/iphone-pair.png`: two crops of the iPhone 13 dark screenshot side by side in phone frames (top of the page, then
  the live map), landscape so it fills the slot instead of leaving a narrow portrait strip.
Colours come from the `:root` variables in `deck/tema.css`. Prints one JSON line with the sizes.
"""

from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
THEME = ROOT / "deck" / "tema.css"
OUT = ROOT / "deck" / "img"
PHONE_SRC = ROOT / "docs" / "screens" / "live-iphone13-dark.png"

SLOT_W = 760  # svg width in px; the slot is ~765 px wide with a 2 px border on each side
BOX_W, BOX_H = 280, 64
NAME_PX, LABEL_PX = 28, 24


def palette() -> dict[str, str]:
    css = THEME.read_text(encoding="utf-8")
    return dict(re.findall(r"--([a-z-]+):\s*(#[0-9a-fA-F]{3,8})", css))


def font_face(family: str, file: str) -> str:
    data = base64.b64encode((ROOT / "static" / "fonts" / file).read_bytes()).decode()
    return "@font-face{font-family:'%s';src:url(data:font/woff2;base64,%s) format('woff2')}" % (family, data)


def box(x: int, y: int, name: str, c: dict[str, str], kind: str) -> str:
    """kind: plain (rule border), transform (accent border), hero (accent fill)."""
    stroke = c["rule"] if kind == "plain" else c["accent"]
    fill = c["accent"] if kind == "hero" else c["paper"]
    ink = c["paper"] if kind == "hero" else c["ink"]
    return (
        f'<rect x="{x}" y="{y}" width="{BOX_W}" height="{BOX_H}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="3"/>'
        f'<text x="{x + BOX_W // 2}" y="{y + BOX_H // 2 + 10}" class="n" fill="{ink}" text-anchor="middle">{name}</text>'
    )


def line(points: list[tuple[int, int]], c: dict[str, str], arrow: bool = True) -> str:
    d = " ".join(f"{x},{y}" for x, y in points)
    end = ' marker-end="url(#a)"' if arrow else ""
    return f'<polyline points="{d}" fill="none" stroke="{c["muted"]}" stroke-width="3"{end}/>'


def topic(x: int, y: int, name: str, c: dict[str, str]) -> str:
    return f'<text x="{x}" y="{y}" class="t" fill="{c["ink"]}">{name}</text>'


def architecture_svg(c: dict[str, str]) -> str:
    """The five blocks as they run in the Condense workspace (ADR 0025); the dashboard sits outside it, on our host."""
    mid = SLOT_W // 2
    left, right = 60, SLOT_W - 60 - BOX_W  # x of the two-column boxes
    lc, rc = left + BOX_W // 2, right + BOX_W // 2
    h = 640
    # Workspace frame: full width down to y 496, then only the left column (the relay) down to y 600.
    split_x = left + BOX_W + 16
    frame = (
        f"M32,16 H{SLOT_W - 32} Q{SLOT_W - 16},16 {SLOT_W - 16},32 V496 H{split_x} V584"
        f" Q{split_x},600 {split_x - 16},600 H32 Q16,600 16,584 V32 Q16,16 32,16 Z"
    )
    parts = [
        f'<rect width="{SLOT_W}" height="{h}" fill="{c["paper"]}"/>',
        f'<path d="{frame}" fill="none" stroke="{c["rule"]}" stroke-width="3" stroke-dasharray="10 8"/>',
        f'<text x="40" y="56" class="t" fill="{c["accent"]}">Condense workspace</text>',
        f'<rect x="{SLOT_W - 262}" y="37" width="22" height="22" rx="4" fill="none" stroke="{c["accent"]}" stroke-width="3"/>',
        f'<text x="{SLOT_W - 228}" y="56" class="l" fill="{c["muted"]}">Kalis transform</text>',
        box(mid - BOX_W // 2, 80, "kalis-gen", c, "plain"),
        line([(mid, 144), (mid, 196)], c),
        topic(mid + 14, 180, "kalis_gen", c),
        box(mid - BOX_W // 2, 200, "kalis-inject", c, "transform"),
        line([(mid, 264), (mid, 300)], c, arrow=False),
        topic(mid + 14, 292, "kalis_injected", c),
        line([(lc, 300), (rc, 300)], c, arrow=False),
        line([(lc, 300), (lc, 336)], c),
        line([(rc, 300), (rc, 336)], c),
        box(left, 340, "kalis-naive", c, "transform"),
        box(right, 340, "kalis-correct", c, "hero"),
        line([(lc, 404), (lc, 480)], c, arrow=False),
        line([(rc, 404), (rc, 480)], c, arrow=False),
        topic(lc + 14, 444, "kalis_naive_out", c),
        topic(rc + 14, 444, "kalis_out", c),
        line([(lc, 480), (rc, 480)], c, arrow=False),
        line([(lc, 480), (lc, 516)], c),
        box(left, 520, "kalis-relay", c, "plain"),
        line([(left + BOX_W, 552), (right - 4, 552)], c),
        box(right, 520, "dashboard", c, "plain"),
        f'<text x="{rc}" y="622" class="l" fill="{c["muted"]}" text-anchor="middle">on our host, over HTTPS</text>',
    ]
    style = (
        font_face("Figtree", "figtree-latin.woff2") + font_face("Geist Mono", "geist-mono-latin.woff2")
        + f".n{{font:600 {NAME_PX}px Figtree,sans-serif}}.t{{font:500 {LABEL_PX}px 'Geist Mono',monospace}}"
        + f".l{{font:500 {LABEL_PX}px Figtree,sans-serif}}"
    )
    marker = (
        '<marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto">'
        f'<path d="M0,0 L10,5 L0,10 z" fill="{c["muted"]}"/></marker>'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{SLOT_W}" height="{h}" viewBox="0 0 {SLOT_W} {h}"'
        ' role="img" aria-label="Kalis: five blocks in the Condense workspace">'
        f"<title>Kalis: five blocks in the Condense workspace</title><defs><style>{style}</style>{marker}</defs>"
        + "".join(parts) + "</svg>\n"
    )


def hex_rgb(v: str) -> tuple[int, int, int]:
    v = v.lstrip("#")
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def phone_pair(c: dict[str, str]) -> Image.Image:
    """Two phone frames at 2x the slot (1520 px wide): page top, then the live map panel and legend."""
    src = Image.open(PHONE_SRC).convert("RGB")
    pad, gap, bezel, radius = 40, 40, 14, 64
    frame_w = (2 * SLOT_W - 2 * pad - gap) // 2
    screen_w = frame_w - 2 * bezel
    crop_h = 1700  # source px (3x): page top through the live score card, and the map to the end of its legend (ADR 0033 layout)
    starts = (0, 4629)
    screen_h = round(crop_h * screen_w / src.width)
    frame_h = screen_h + 2 * bezel
    canvas = Image.new("RGB", (2 * SLOT_W, frame_h + 2 * pad), hex_rgb(c["paper"]))
    draw = ImageDraw.Draw(canvas)
    for i, top in enumerate(starts):
        x = pad + i * (frame_w + gap)
        draw.rounded_rectangle((x, pad, x + frame_w, pad + frame_h), radius, fill=hex_rgb(c["rule"]))
        shot = src.crop((0, top, src.width, top + crop_h)).resize((screen_w, screen_h), Image.LANCZOS)
        mask = Image.new("L", shot.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, *shot.size), radius - bezel, fill=255)
        canvas.paste(shot, (x + bezel, pad + bezel), mask)
    return canvas


def main() -> int:
    c = palette()
    missing = {"paper", "ink", "accent", "muted", "rule"} - c.keys()
    if missing:
        print(json.dumps({"error": f"theme variables missing: {sorted(missing)}"}))
        return 1
    svg = OUT / "seni-bina.svg"
    svg.write_text(architecture_svg(c), encoding="utf-8")
    png = OUT / "iphone-pair.png"
    img = phone_pair(c)
    img.save(png, optimize=True)
    print(json.dumps({"svg": str(svg.relative_to(ROOT)), "svg_bytes": svg.stat().st_size,
                      "png": str(png.relative_to(ROOT)), "png_size": img.size, "png_bytes": png.stat().st_size}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
