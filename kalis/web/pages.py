"""Server-rendered pages: an HTML file from `static/html/` with `{{key}}` filled from `config/i18n/<lang>.json`."""

from __future__ import annotations

import html
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from kalis import config

STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"
_SLOT = re.compile(r"\{\{\s*([a-z0-9_.]+)\s*\}\}")
PAGES = ("live", "device", "health", "about")


@lru_cache(maxsize=8)
def _template(name: str) -> str:
    return (STATIC_DIR / "html" / f"{name}.html").read_text(encoding="utf-8")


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
    values = {**msgs, "lang": lang, "title": msgs[f"{page}.title"].replace("{device}", str((extra or {}).get("device", ""))), "lang.other": other, "page": page,
              "i18n.json": json.dumps(msgs, ensure_ascii=False), **(extra or {})}
    return _SLOT.sub(lambda m: html.escape(str(values[m.group(1)])) if m.group(1) in values else m.group(0),
                     _template("_layout").replace("{{> body}}", _template(page)))
