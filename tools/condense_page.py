"""Owner's Condense install page (PRD 5.2, ADR 0008, Path B in ADR 0012) -> `~/portal/uploads/kalis-CONDENSE.html`.

Run: `uv run --frozen python tools/condense_page.py` (add `--out <file>` to write elsewhere, `--env-file` for a test input).
Topic names come from `config/kalis.json`, Condense labels from `config/condense.json`, words from `tools/condense-page.html`.
No secret reaches the page: only the keys named in `kafka_env_keys` are taken from the local env file (never the password),
and the dashboard relay stays on the host, so the ingest token is not needed in Condense.
The page uses no storage APIs and copies with `document.execCommand`, because the owner's file drop opens it in a sandbox.
"""

from __future__ import annotations

import argparse
import html
import os
import subprocess
import sys
from pathlib import Path
from string import Template
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kalis import config  # noqa: E402
from kalis.kafka_io import topics_for  # noqa: E402

TOOLS = Path(__file__).resolve().parent
TEMPLATE = TOOLS / "condense-page.html"
INDENT = "    "


def shared() -> dict[str, str]:
    """Style and script both owner pages share (tools/owner-page.css, tools/owner-page.js)."""
    return {"style": (TOOLS / "owner-page.css").read_text(encoding="utf-8").rstrip("\n"),
            "script": (TOOLS / "owner-page.js").read_text(encoding="utf-8").rstrip("\n")}


def row(label: str, value: str) -> str:
    return (f'{INDENT}<div class="val"><span class="k">{html.escape(label)}</span>'
            f'<code>{html.escape(value)}</code><button type="button" class="copy">Salin</button></div>')


def rows(pairs: list[tuple[str, str]]) -> str:
    return "\n".join(row(k, v) for k, v in pairs)


def topic(cfg: dict[str, Any], short: str) -> str:
    kafka = cfg["kafka"]
    return f"{kafka['team_prefix']}{kafka['topics'][short]}"


def transform_blocks(cfg: dict[str, Any], modes: list[str]) -> str:
    blocks = []
    for mode in modes:
        t_in, t_out = topics_for(mode, cfg, {})
        body = rows([("MODE", mode), ("Input Topic (dan ENV KALIS_TOPIC_IN)", t_in or ""),
                     ("Output Topic (dan ENV KALIS_TOPIC_OUT)", t_out)])
        blocks.append(f'  <div class="vals">\n{INDENT}<h3>Transform kalis, MODE={html.escape(mode)}</h3>\n{body}\n  </div>')
    return "\n".join(blocks)


def used_topics(cfg: dict[str, Any]) -> list[str]:
    """The topics this pipeline uses: the simulator's raw topic plus the ones created for Kalis (kafka.create)."""
    return [topic(cfg, "raw")] + [topic(cfg, short) for short in cfg["kafka"]["create"]]


def commit_id() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return out.stdout.strip() or "unknown"


def read_env_keys(path: Path, keys: list[str]) -> dict[str, str]:
    """Only the named keys of a KEY=VALUE file; anything else in it (the password) is never kept."""
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key.strip() in keys:
            found[key.strip()] = value.strip().strip('"').strip("'")
    return {k: found.get(k, "isi dari thread Discord «Kalis»") for k in keys}


def render(cfg: dict[str, Any], page: dict[str, Any], commit: str, kafka_env: dict[str, str]) -> str:
    app, git, minutes = page["application"], page["git"], page["minutes"]
    values = {
        "total_min": str(sum(minutes.values())),
        **{f"min_{k}": str(v) for k, v in minutes.items()},
        "steps_n": str(len(minutes)),
        "git_provider": html.escape(git["provider"]),
        "git_user": html.escape(git["sign_in_as"]),
        "console": html.escape(page["console"]),
        "workspace": html.escape(page["workspace"]),
        "min_width": str(page["min_width_px"]),
        "rows_app": rows([("Version Control", git["provider"]), ("Repository", git["repo"]), ("Branch", git["branch"]),
                          ("Application Name", app["name"]), ("About", app["about"])]),
        "rows_env": rows(list(kafka_env.items()) + list(page["env_extra"].items())),
        "rows_build": rows([("Docker Image Name", app["image"]), ("Tag", app["tag"])]),
        "rows_publish": rows([("Publish as", app["publish_as"]), ("Version", app["version"])]),
        "rows_topics": rows([("Topik", t) for t in used_topics(cfg)]),
        "topic_raw": html.escape(topic(cfg, "raw")),
        "topic_gen": html.escape(topic(cfg, "gen")),
        "version": html.escape(app["version"]),
        "blocks_transforms": transform_blocks(cfg, page["transforms"]),
        "row_stop": row("Arahan pelayan (sesi pembantu)", page["host"]["stop"]),
        "row_fleet": row("Arahan pelayan (sesi pembantu)", page["host"]["fleet"]),
        "dashboard": html.escape(page["dashboard"]),
        "rows_note": row("Nota", "configure condense siap"),
        "commit": html.escape(commit),
        **shared(),
    }
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(values)


def write_atomic(path: Path, text: str) -> None:
    """Write via a temp file in the same folder, then rename, so a reader never sees half a page."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def main(argv: list[str] | None = None) -> int:
    page = config.load_json("condense.json")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=page["page_out"])
    ap.add_argument("--env-file", default=page["kafka_env_file"])
    args = ap.parse_args(argv)
    kafka_env = read_env_keys(Path(os.path.expanduser(args.env_file)), page["kafka_env_keys"])
    text = render(config.load_json("kalis.json"), page, commit_id(), kafka_env)
    out = Path(os.path.expanduser(args.out))
    write_atomic(out, text)
    print(f"wrote {out} ({len(text.encode())} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
