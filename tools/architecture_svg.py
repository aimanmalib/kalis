"""Draw docs/architecture.svg from the config that runs the pipeline (PJ5 d, ADR 0021).

    uv run --frozen python tools/architecture_svg.py           # rewrite docs/architecture.svg
    uv run --frozen python tools/architecture_svg.py --check   # rc 1 when the committed file is stale

Blocks and their order come from `config/condense.json` `blocks`, topic wiring from `config/kalis.json` `kafka` (`modes`
and `relay`), where the blocks run from `config/web.json` `blocks_on` (`host` until the Condense install, then `condense`),
labels from `config/condense.json` `diagram`, colours from the light `:root` variables in `static/app.css`. Changing any of
those and rerunning redraws the diagram; nothing about the pipeline is typed in here.
"""

from __future__ import annotations

import json
import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "architecture.svg"

W, H = 1200, 522
PAD = 20
TOPIC_H, TOPIC_W = 32, 122
BLOCK_H, BLOCK_W = 58, 142
DASH_H = 62
FLOW = ["generator", "inject", "correct", "naive", "relay"]
# drawing grid: column and row of each block (layout only; which blocks exist and how they connect come from config)
LAYOUT = {"generator": (0, "mid"), "inject": (2, "mid"), "correct": (4, "top"), "naive": (4, "bottom"), "relay": (6, "mid")}


def load(name: str) -> dict:
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))


def palette() -> dict[str, str]:
    css = (ROOT / "static" / "app.css").read_text(encoding="utf-8")
    first_root = css[css.index(":root"):]
    first_root = first_root[: first_root.index("}")]
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{3,8})", first_root))


def model() -> dict:
    """Everything the drawing needs, read from config."""
    condense, kalis, web = load("condense.json"), load("kalis.json"), load("web.json")
    kafka = kalis["kafka"]
    prefix = kafka["team_prefix"]
    modes = [b["mode"] for b in condense["blocks"]]
    blocks = sorted(modes, key=lambda m: FLOW.index(m) if m in FLOW else len(FLOW))
    edges: list[tuple[str, str, str]] = []  # (from, to, label); topic names carry the prefix
    for mode, wiring in kafka["modes"].items():
        if mode not in blocks:
            continue
        if "in" in wiring:
            edges.append((prefix + kafka["topics"][wiring["in"]], mode, ""))
        edges.append((mode, prefix + kafka["topics"][wiring["out"]], ""))
    diagram = condense["diagram"]
    if "relay" in blocks:
        for short, spec in kafka["relay"]["topics"].items():
            label = diagram["truth"] if spec["stream"] == "truth" else ""
            edges.append((prefix + kafka["topics"][short], "relay", label))
        edges.append(("relay", "dashboard", ""))
    used = [prefix + kafka["topics"][t] for t in kafka["create"]]
    return {"blocks": blocks, "topics": used, "raw": prefix + kafka["topics"]["raw"], "edges": edges,
            "on": web["blocks_on"], "d": diagram}


def text(x: float, y: float, cls: str, s: str, anchor: str = "middle") -> str:
    return f'<text class="{cls}" x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}">{escape(s)}</text>'


def render(m: dict, c: dict[str, str]) -> str:
    d = m["d"]
    in_condense = m["on"] == "condense"
    rows = {"top": 160, "mid": 238, "bottom": 316}
    # a block's column and row; a topic sits one column right of the block that writes it, on the same row
    place = {mode: (col, rows[row]) for mode, (col, row) in LAYOUT.items() if mode in m["blocks"]}
    for src, dst, _ in m["edges"]:
        if src in m["blocks"] and dst not in m["blocks"] and dst != "dashboard":
            place[dst] = (place[src][0] + 1, place[src][1])
    col_w = (W - 2 * PAD - 40) / 7
    x_of = {k: PAD + 20 + col_w * (col + 0.5) for k, (col, _) in place.items()}
    y_of = {k: y for k, (_, y) in place.items()}
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
        'aria-labelledby="t d">',
        f'<title id="t">{escape(d["title"])}</title>',
        '<desc id="d">' + escape(describe(m)) + "</desc>",
        "<style>"
        f".bg{{fill:{c['paper']}}} .zone{{fill:{c['zone']};stroke:{c['rule']};stroke-width:1.5}}"
        f" .cz{{fill:none;stroke:{c['signal']};stroke-width:1.5}}"
        f" .box{{fill:{c['paper']};stroke:{c['ink']};stroke-width:1.5}} .kalis{{fill:{c['signal']};stroke:{c['ink']};stroke-width:1.5}}"
        f" .topic{{fill:{c['soft']};stroke:{c['signal']};stroke-width:1.2}} .ghost{{fill:none;stroke:{c['ink-2']};stroke-dasharray:5 4}}"
        f" .z{{font:600 15px Figtree,system-ui,sans-serif;fill:{c['ink']}}}"
        f" .h{{font:600 15px 'Geist Mono',ui-monospace,monospace;fill:{c['ink']}}} .hw{{font:600 15px 'Geist Mono',ui-monospace,monospace;fill:{c['paper']}}}"
        f" .b{{font:12px Figtree,system-ui,sans-serif;fill:{c['ink-2']}}} .bw{{font:12px Figtree,system-ui,sans-serif;fill:{c['paper']}}}"
        f" .m{{font:12.5px 'Geist Mono',ui-monospace,monospace;fill:{c['ink']}}} .s{{font:12px Figtree,system-ui,sans-serif;fill:{c['ink-2']}}}"
        f" .ln{{stroke:{c['ink']};stroke-width:1.4;fill:none;marker-end:url(#a)}} .lg{{stroke:{c['ink-2']};stroke-width:1.2;fill:none;stroke-dasharray:4 4;marker-end:url(#a)}}"
        "</style>",
        f'<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        f'<path d="M0 0L10 5L0 10z" fill="{c["ink"]}"/></marker></defs>',
        f'<rect class="bg" width="{W}" height="{H}"/>',
    ]
    # frame around the pipeline: the Condense workspace once the blocks run there, our host until then
    top, bottom = rows["top"] - 76, rows["bottom"] + 80
    out.append(f'<rect class="{"cz" if in_condense else "zone"}" x="{PAD}" y="{top}" width="{W - 2 * PAD}" '
               f'height="{bottom - top}" rx="14"/>')
    out.append(text(PAD + 18, top + 28, "z", d["workspace"] if in_condense else d["host_blocks"], "start"))
    # legend and the simulator topic nobody reads, above the frame
    out.append(f'<rect class="topic" x="{PAD}" y="{PAD + 8}" width="44" height="22" rx="11"/>')
    out.append(text(PAD + 56, PAD + 24, "s", d["condense"], "start"))
    sx = W - PAD - 360
    out.append(f'<rect class="ghost" x="{sx}" y="{PAD + 6}" width="120" height="26" rx="6"/>')
    out.append(text(sx + 60, PAD + 24, "b", d["simulator"]))
    out.append(f'<path class="lg" d="M{sx + 120} {PAD + 19}H{sx + 150}"/>')
    out.append(f'<rect class="topic" x="{sx + 152}" y="{PAD + 6}" width="96" height="26" rx="13"/>')
    out.append(text(sx + 200, PAD + 24, "m", m["raw"]))
    out.append(text(W - PAD, PAD + 52, "s", d["simulator_note"], "end"))
    # edges first, so boxes sit on top of line ends
    truth_y = rows["bottom"] + 56
    for src, dst, label in m["edges"]:
        if dst == "dashboard":
            continue
        x1, y1, x2, y2 = x_of[src] + half(src, m), y_of[src], x_of[dst] - half(dst, m), y_of[dst]
        if label:  # the truth side runs under the pipeline
            x1 = x_of[src]
            xe = x_of[dst] - 34
            out.append(f'<path class="ln" d="M{x1:.0f} {y1 + 16}V{truth_y}H{xe:.0f}V{y2 + BLOCK_H / 2}"/>')
            out.append(text((x1 + xe) / 2, truth_y - 8, "s", label))
        elif y1 == y2:
            out.append(f'<path class="ln" d="M{x1:.0f} {y1}H{x2:.0f}"/>')
        else:
            mid = x2 - 22
            out.append(f'<path class="ln" d="M{x1:.0f} {y1}H{mid:.0f}V{y2}H{x2:.0f}"/>')
    for k in place:
        x, y = x_of[k], y_of[k]
        if k in m["blocks"]:
            kalis = k == "correct"
            out.append(f'<rect class="{"kalis" if kalis else "box"}" x="{x - BLOCK_W / 2:.0f}" y="{y - BLOCK_H / 2:.0f}" '
                       f'width="{BLOCK_W}" height="{BLOCK_H}" rx="10"/>')
            out.append(text(x, y - 4, "hw" if kalis else "h", k))
            out.append(text(x, y + 16, "bw" if kalis else "b", d["note"].get(k, "")))
        else:
            out.append(f'<rect class="topic" x="{x - TOPIC_W / 2:.0f}" y="{y - TOPIC_H / 2:.0f}" width="{TOPIC_W}" '
                       f'height="{TOPIC_H}" rx="{TOPIC_H / 2:.0f}"/>')
            out.append(text(x, y + 4, "m", k))
    # dashboard on our host, under the relay
    host_top = bottom + 18
    out.append(f'<rect class="zone" x="{PAD}" y="{host_top}" width="{W - 2 * PAD}" height="{H - PAD - host_top}" rx="14"/>')
    out.append(text(PAD + 18, host_top + 30, "z", d["host"], "start"))
    if "relay" in place:
        rx, dash_w = x_of["relay"], 470
        dx = W - PAD - 16 - dash_w
        dy = host_top + 14
        out.append(f'<path class="ln" d="M{rx:.0f} {y_of["relay"] + BLOCK_H / 2}V{dy}"/>')
        out.append(f'<rect class="box" x="{dx:.0f}" y="{dy}" width="{dash_w}" height="{DASH_H}" rx="10"/>')
        out.append(text(dx + 16, dy + 26, "h", d["dashboard"], "start"))
        out.append(text(dx + 16, dy + 48, "b", d["dashboard_note"], "start"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def half(k: str, m: dict) -> float:
    return (BLOCK_W if k in m["blocks"] else TOPIC_W) / 2


def describe(m: dict) -> str:
    where = "in the Condense workspace" if m["on"] == "condense" else "on our host until the Condense install"
    flows = "; ".join(f"{a} to {b}" + (f" ({lab})" if lab else "") for a, b, lab in m["edges"])
    return (f"Kafka topics {', '.join(m['topics'])} on the Condense sandbox cluster. Five blocks from one image run {where}: "
            f"{flows}. A Condense Data Simulator fills {m['raw']}, which Kalis does not read.")


def main(argv: list[str]) -> int:
    svg = render(model(), palette())
    if "--check" in argv:
        same = OUT.exists() and OUT.read_text(encoding="utf-8") == svg
        print("architecture.svg " + ("up to date" if same else "STALE: rerun tools/architecture_svg.py"))
        return 0 if same else 1
    OUT.write_text(svg, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(svg)} bytes, blocks_on={model()['on']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
