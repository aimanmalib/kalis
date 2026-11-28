"""Owner's Condense install page (PRD 5.2, ADR 0008, Path B in ADR 0012) -> `~/portal/uploads/kalis-CONDENSE.html`.

Run: `uv run --frozen python tools/condense_page.py` (add `--out <file>` to write elsewhere, `--env-file` for a test input).
Three applications from one repo, five pipeline blocks (ADR 0017). Topic names come from `config/kalis.json`, Condense labels
from `config/condense.json`, words from `tools/condense-page.html`. No secret reaches the page: only the keys named in
`kafka_env_keys` are taken from the local env file (never the password); the Kafka password and the dashboard ingest token are
Password ENVs the owner types, and the page only says where each comes from.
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


def block_topics(cfg: dict[str, Any], mode: str) -> tuple[list[str], str | None]:
    """(input topics, output topic) of one pipeline block, from kalis.json: the relay reads every topic it forwards and writes
    no topic (its output is the dashboard)."""
    kafka = cfg["kafka"]
    if mode == "relay":
        return [topic(cfg, short) for short in kafka["relay"]["topics"]], None
    t_in, t_out = topics_for(mode, cfg, {"KAFKA_TOPIC_PREFIX": kafka["team_prefix"]})
    return ([t_in] if t_in else []), t_out


def pipeline_blocks(cfg: dict[str, Any], page: dict[str, Any]) -> str:
    """One box of values per pipeline block, in deploy order: application, MODE, topics, extra ENVs, Password ENVs."""
    kinds = {app["name"]: app["publish_as"] for app in page["applications"]}
    out = []
    for block in page["blocks"]:
        t_in, t_out = block_topics(cfg, block["mode"])
        pairs = [("MODE", block["mode"])]
        pairs += [("Input Topic", t) for t in t_in]
        if t_out:
            pairs.append(("Output Topic", t_out))
        pairs += list(block["env"].items())
        body = rows(pairs)
        secrets = "\n".join(
            f'{INDENT}<div class="val"><span class="k">{html.escape(name)} (jenis Password)</span>'
            f'<code>{html.escape(page["passwords"][name])}</code><span></span></div>' for name in block["passwords"])
        title = f'{html.escape(kinds[block["app"]])} <code>{html.escape(block["app"])}</code>, MODE={html.escape(block["mode"])}'
        out.append(f'  <div class="vals">\n{INDENT}<h3>{title}</h3>\n{body}' + (f"\n{secrets}" if secrets else "") + "\n  </div>")
    return "\n".join(out)


def app_rows(page: dict[str, Any]) -> str:
    """Create, Build and Publish values for each application, all from the same repo and branch."""
    git = page["git"]
    out = []
    for app in page["applications"]:
        body = rows([("Repository", git["repo"]), ("Branch", git["branch"]), ("Application Name", app["name"]),
                     ("About", app["about"]), ("Docker Image Name", app["image"]), ("Tag", app["tag"]),
                     ("Publish as", app["publish_as"]), ("Version", app["version"])])
        out.append(f'  <div class="vals">\n{INDENT}<h3>{html.escape(app["publish_as"])} <code>{html.escape(app["name"])}</code></h3>\n'
                   f"{body}\n  </div>")
    return "\n".join(out)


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
    git, minutes = page["git"], page["minutes"]
    first, *more = page["applications"]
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
                          ("Application Name", first["name"]), ("About", first["about"])]),
        "rows_env": rows(list(kafka_env.items()) + list(page["env_extra"].items())),
        "password_kafka": html.escape(page["passwords"]["KAFKA_SASL_PASSWORD"]),
        "rows_build": rows([("Docker Image Name", first["image"]), ("Tag", first["tag"])]),
        "rows_publish": rows([("Publish as", first["publish_as"]), ("Version", first["version"])]),
        "first_app": html.escape(first["name"]),
        "apps_more": app_rows({**page, "applications": more}),
        "apps_n": str(len(page["applications"])),
        "blocks_n": str(len(page["blocks"])),
        "rows_topics": rows([("Topik", t) for t in used_topics(cfg)]),
        "topic_raw": html.escape(topic(cfg, "raw")),
        "blocks_pipeline": pipeline_blocks(cfg, page),
        "row_stop": row("Arahan pelayan (sesi pembantu)", page["host"]["stop"]),
        "row_fleet": row("Arahan pelayan (sesi pembantu)", page["host"]["fleet"]),
        "row_token": row("Arahan pelayan (sesi pembantu)", page["host"]["token"]),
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
