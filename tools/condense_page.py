"""Owner's Condense install page (PRD 5.2, ADR 0008) -> `~/portal/uploads/kalis-CONDENSE.html`.

Run: `uv run --frozen python tools/condense_page.py` (add `--out <file>` to write elsewhere, `--token-file`, `--env-file` for test inputs).
Topic names come from `config/kalis.json`, Condense labels from `config/condense.json`, words from `tools/condense-page.html`.
The ingest token is read from its file at render time and appears only inside the three output URLs; the Kafka password is never
kept: only the keys named in `kafka_env_keys` are taken from the local env file.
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

TEMPLATE = Path(__file__).resolve().parent / "condense-page.html"
INDENT = "    "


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
        body = rows([("MODE", mode), ("KALIS_TOPIC_IN (Input Topic)", t_in or ""), ("KALIS_TOPIC_OUT (Output Topic)", t_out)])
        blocks.append(f'  <div class="vals">\n{INDENT}<h3>Transform kalis, MODE={html.escape(mode)}</h3>\n{body}\n  </div>')
    return "\n".join(blocks)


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


def render(cfg: dict[str, Any], page: dict[str, Any], token: str, commit: str, kafka_env: dict[str, str]) -> str:
    if not token or any(c.isspace() for c in token):
        raise ValueError("ingest token is empty or has whitespace")
    app = page["application"]
    split = page["split"]
    minutes = page["minutes"]
    expr = f'{split["field"]} == "{split["equals"]}"'
    values = {
        "total_min": str(sum(minutes.values())),
        **{f"min_{k}": str(v) for k, v in minutes.items()},
        "rows_app": rows([("Repository", app["repo"]), ("Branch", app["branch"]), ("Application Name", app["name"]),
                          ("Publish as a custom", app["publish_as"]), ("Version", app["version"]), ("About", app["about"])]),
        "rows_kafka": rows(list(kafka_env.items())),
        "rows_build": rows([("Docker Image Name", app["image"]), ("Tag", app["tag"])]),
        "rows_topics": rows([("Topik", topic(cfg, short)) for short in cfg["kafka"]["topics"]]),
        "topic_raw": html.escape(topic(cfg, "raw")),
        "version": html.escape(app["version"]),
        "blocks_transforms": transform_blocks(cfg, page["transforms"]),
        "rows_split": rows([("Input Topic", topic(cfg, split["input"])), ("Medan", split["field"]),
                            ("Sama dengan", split["equals"]), ("Ungkapan", expr),
                            ("Padan: Output Topic utama", topic(cfg, split["match"])),
                            ("Tidak padan: Output Topic kedua", topic(cfg, split["other"]))]),
        "rows_outputs": rows([(f"Input Topic {topic(cfg, o['topic'])}, URL",
                               f"{page['ingest_base'].rstrip('/')}/{token}/{o['stream']}") for o in page["outputs"]]),
        "rows_note": row("Nota", "configure condense siap"),
        "kafka_console": html.escape(page["kafka_console"]),
        "commit": html.escape(commit),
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
    ap.add_argument("--token-file", default=page["token_file"])
    ap.add_argument("--env-file", default=page["kafka_env_file"])
    args = ap.parse_args(argv)
    token = Path(os.path.expanduser(args.token_file)).read_text(encoding="utf-8").strip()
    kafka_env = read_env_keys(Path(os.path.expanduser(args.env_file)), page["kafka_env_keys"])
    text = render(config.load_json("kalis.json"), page, token, commit_id(), kafka_env)
    out = Path(os.path.expanduser(args.out))
    write_atomic(out, text)
    print(f"wrote {out} ({len(text.encode())} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
