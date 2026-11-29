"""Owner's submission page (ADR 0015) -> `~/portal/uploads/kalis-HANTAR.html`.

Run: `uv run --frozen python tools/hantar_page.py` (add `--out <file>` to write elsewhere).
Form text comes from `docs/hantar/HANTAR.md` (one `## ` section per form field), the field order and literal values from
`config/hantar.json`, the words around them from `tools/hantar-page.html`. Every `<<TBD` slot still open in the text is listed
at the top of the page, so the owner sees at once whether it is ready to submit. Re-render after the last commit: the page
prints the full commit id the form asks for. It refuses to render from a tree with uncommitted changes (the commit id would
name a commit without them); `--allow-dirty` renders a preview anyway, marked as such in the footer.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from string import Template
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from condense_page import INDENT, row, rows, shared, write_atomic  # noqa: E402

from kalis import config  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent / "hantar-page.html"
TBD = re.compile(r"<<TBD ([^>]+)>>")
MYT = timezone(timedelta(hours=8))
SHORT = 90  # a one-line value up to this many characters gets the compact row, not a text block


def sections(text: str) -> dict[str, str]:
    """`## Name` -> body, and `## Name/### Sub` -> sub body. The body of a section with subsections stops at its first `###`."""
    out: dict[str, str] = {}
    top = sub = None
    buf: list[str] = []

    def flush() -> None:
        if top is None:
            return
        key = f"{top}/{sub}" if sub else top
        out[key] = "\n".join(buf).strip()

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            top, sub, buf = line[3:].strip(), None, []
        elif line.startswith("### ") and top is not None:
            flush()
            sub, buf = line[4:].strip(), []
        else:
            buf.append(line)
    flush()
    return out


def open_slots(text: str) -> list[str]:
    return sorted(set(TBD.findall(text)))


def words(text: str) -> int:
    return len(text.split())


def block(label: str, value: str, kind: str = "", limit: int | None = None) -> str:
    """A long value: label with word count, the text as a wrapped block, copy button below. Over `limit` characters = red bar."""
    over = limit is not None and len(value) > limit
    cls = "val" + (" tbd" if TBD.search(value) or over else "") + (f" {kind}" if kind else "")
    if over:
        label = f"{label} (TERLALU PANJANG: {len(value)} > {limit} aksara)"
    if kind != "fill" and not over and "\n" not in value and len(value) <= SHORT:
        return row(label, value)
    if kind == "fill":
        return (f'{INDENT}<div class="{cls}"><span class="k">{html.escape(label)}</span>'
                f'<code>{html.escape(value)}</code></div>')
    return (f'{INDENT}<div class="{cls}"><span class="k">{html.escape(label)} '
            f'<span class="words">({words(value)} patah, {len(value)} aksara)</span></span>'
            f'<code class="block">{html.escape(value)}</code><button type="button" class="copy">Salin</button></div>')


def resolve(source: str, texts: dict[str, str], sha: str) -> tuple[str, str]:
    """Form source -> (value, kind). Raises KeyError for a section missing from the text file."""
    if "+" in source:
        return "\n\n".join(resolve(part, texts, sha)[0] for part in source.split("+")), ""
    kind, _, arg = source.partition(":")
    if kind == "md":
        return texts[arg], ""
    if kind == "mdh":
        return f"{arg}\n\n{texts[arg]}", ""
    if kind == "val":
        return arg, ""
    if kind == "sha":
        return sha, ""
    if kind == "fill":
        return f"Anda isi: {arg}", "fill"
    raise ValueError(f"unknown form source {source!r}")


def state_block(slots: list[str], rendered: str) -> str:
    if not slots:
        return (f'<section class="state"><h2>Teks sedia</h2><p>Tiada slot kosong dalam teks hantar pada {html.escape(rendered)}.</p>'
                "</section>")
    items = "\n".join(f"    <li><code>{html.escape(s)}</code></li>" for s in slots)
    return (f'<section class="state open"><h2>Belum sedia: {len(slots)} slot kosong</h2>\n'
            "  <p>Slot ini diisi bila faktanya wujud (muat naik video, komit terakhir). Medan yang memuatnya "
            "bertanda jalur merah di langkah 6.</p>\n"
            f"  <ul>\n{items}\n  </ul>\n</section>")


def about_rows(about: dict[str, Any]) -> str:
    """Copy rows for the repo About box: description, website, then one row per topic (GitHub takes topics one at a time)."""
    pairs = [("About: Description", about["description"]), ("About: Website", about["website"])]
    pairs += [(f"Topic {i}", t) for i, t in enumerate(about["topics"], 1)]
    return rows(pairs)


def git(*args: str) -> str:
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return out.stdout.strip() or "unknown"


def dirty() -> list[str]:
    """Paths `git status --porcelain` reports; empty outside a git checkout (an exported archive has no commit to name)."""
    status = git("status", "--porcelain")
    return [] if status == "unknown" else status.splitlines()


def render(page: dict[str, Any], text: str, sha: str, rendered: str) -> str:
    texts = sections(text)
    form = []
    for field in page["form"]:
        value, kind = resolve(field["source"], texts, sha)
        form.append(block(field["label"], value, kind, field.get("max")))
    yt = page["youtube"]
    description = resolve(yt["description_section"], texts, sha)[0] + "\n\n" + yt["description_tail"]
    minutes = page["minutes"]
    values = {
        **shared(),
        "total_min": str(sum(minutes.values())),
        **{f"min_{k}": str(v) for k, v in minutes.items()},
        "steps_n": str(len(minutes)),
        "deadline_target": html.escape(page["deadline_target"]),
        "deadline_hard": html.escape(page["deadline_hard"]),
        "state": state_block(open_slots(text), rendered),
        "rows_repo": rows([("Tetapan repo", page["repo_settings_url"]), ("Repo", page["repo_url"])]),
        "rows_about": about_rows(page["repo_about"]),
        "video_file": html.escape(page["video_file"]),
        "rows_youtube": "\n".join([row("YouTube Studio", page["youtube_studio"]), row("Title", yt["title"]),
                                   block("Description", description)]),
        "rows_form": "\n".join(form),
        "rows_formlink": row("Borang", page["form_url"]),
        "zip_file": html.escape(Path(os.path.expanduser(page["zip"]["zip_out"])).name),
        "zip_name": html.escape(page["zip"]["name"]),
        "zip_files": html.escape(", ".join(Path(f).name for f in page["zip"]["files"])),
        "rows_note": row("Nota", "configure dihantar "),
        "commit_short": html.escape(sha[:7]),
        "rendered": html.escape(rendered),
    }
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(values)


def write_zip(spec: dict[str, Any], out: Path) -> int:
    """The jury ZIP from committed repo files (fixed timestamps, so the same files give the same bytes). Returns its size."""
    tmp = out.with_name(out.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in spec["files"]:
            info = zipfile.ZipInfo(f"Kalis/{Path(rel).name}", date_time=(2026, 11, 29, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, (ROOT / rel).read_bytes())
    os.replace(tmp, out)
    return out.stat().st_size


def main(argv: list[str] | None = None) -> int:
    page = config.load_json("hantar.json")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=page["page_out"])
    ap.add_argument("--zip-out", help="default: beside --out, named as zip.zip_out")
    ap.add_argument("--allow-dirty", action="store_true", help="render a preview from uncommitted changes")
    args = ap.parse_args(argv)
    changed = dirty()
    if changed and not args.allow_dirty:
        print(f"refusing: {len(changed)} uncommitted change(s), commit first (or --allow-dirty for a preview)",
              file=sys.stderr)
        return 1
    text = (ROOT / page["text_file"]).read_text(encoding="utf-8")
    rendered = datetime.now(MYT).strftime("%d %b %Y %H:%M MYT") + (" (pratonton, belum dikomit)" if changed else "")
    out_html = render(page, text, git("rev-parse", "HEAD"), rendered)
    out = Path(os.path.expanduser(args.out))
    write_atomic(out, out_html)
    zip_out = Path(os.path.expanduser(args.zip_out)) if args.zip_out else out.with_name(Path(page["zip"]["zip_out"]).name)
    print(f"wrote {zip_out} ({write_zip(page['zip'], zip_out)} bytes)")
    print(f"wrote {out} ({len(out_html.encode())} bytes); open slots: {', '.join(open_slots(text)) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
