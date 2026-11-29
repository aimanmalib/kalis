"""Server-rendered pages: an HTML file from `static/html/` with `{{key}}` filled from `config/i18n/<lang>.json`."""

from __future__ import annotations

import hashlib
import html
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from kalis import config

STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"
_SLOT = re.compile(r"\{\{\s*([a-z0-9_.]+)\s*\}\}")
PAGES = ("live", "device", "health", "about", "try")


@lru_cache(maxsize=8)
def _template(name: str) -> str:
    return (STATIC_DIR / "html" / f"{name}.html").read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def site_values() -> dict[str, str]:
    """Public base URL, share image and a short content hash of the static assets (`?v=`), from `config/web.json`.

    The CDN in front keeps .css/.js/.png for hours whatever the origin says, so every asset link carries the hash, and
    the share image carries a hash of its own bytes (link previews must not show a replaced card).
    """
    web = config.load_json("web.json")
    digest = hashlib.sha256()
    for name in web["asset_files"]:
        digest.update((STATIC_DIR / name).read_bytes())
    base = web["public_url"].rstrip("/")
    card = hashlib.sha256((STATIC_DIR / web["share_image"].removeprefix("/static/")).read_bytes()).hexdigest()[:10]
    links = {f"link.{k}": v for k, v in web["links"].items()}
    return {"site.url": base, "site.image": f"{base}{web['share_image']}?v={card}", "asset.v": digest.hexdigest()[:10],
            "blocks_on": web["blocks_on"], **links}


def pick_lang(query: str | None, accept: str | None) -> str:
    """`?lang=` wins; otherwise the first supported language in Accept-Language; otherwise English."""
    if query in config.LANGS:
        return query
    for part in (accept or "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in config.LANGS:
            return code
    return config.DEFAULT_LANG


def render(page: str, lang: str, extra: dict[str, Any] | None = None) -> str:
    """Fill i18n keys (escaped) and `extra` values; an unknown key is left visible so tests catch it."""
    msgs = config.messages(lang)
    other = "ms" if lang == "en" else "en"
    values = {**msgs, **site_values(), "lang": lang, "title": msgs[f"{page}.title"].replace("{device}", str((extra or {}).get("device", ""))), "lang.other": other, "page": page,
              "path.where": msgs[f"path.where_{site_values()['blocks_on']}"],
              "i18n.json": json.dumps(msgs, ensure_ascii=False), **(extra or {})}
    return _SLOT.sub(lambda m: html.escape(str(values[m.group(1)])) if m.group(1) in values else m.group(0),
                     _template("_layout").replace("{{> body}}", _template(page)))
