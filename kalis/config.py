"""Read configuration and UI text from `config/`. Code reads values; it never stores them."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

_DEFAULT_DIR = Path(__file__).resolve().parent.parent / "config"
LANGS = ("en", "ms")
DEFAULT_LANG = "en"


def config_dir() -> Path:
    """`KALIS_CONFIG_DIR` overrides the bundled folder (used by tests and by deployments)."""
    return Path(os.environ.get("KALIS_CONFIG_DIR") or _DEFAULT_DIR)


def load_json(name: str) -> Any:
    with open(config_dir() / name, encoding="utf-8") as fh:
        return json.load(fh)


def settings() -> dict[str, Any]:
    """Engine thresholds and Kafka naming from `config/kalis.json`."""
    return load_json("kalis.json")


def topic(name: str, cfg: dict[str, Any] | None = None) -> str:
    """Full topic name: team prefix (from the Condense login) + the configured short name."""
    kafka = (cfg or settings())["kafka"]
    return f"{kafka['team_prefix']}{kafka['topics'][name]}"


@lru_cache(maxsize=8)
def _messages(lang: str, folder: str) -> dict[str, str]:
    with open(Path(folder) / "i18n" / f"{lang}.json", encoding="utf-8") as fh:
        return json.load(fh)


def messages(lang: str | None) -> dict[str, str]:
    """UI strings for `lang`; unknown languages fall back to English, missing keys to the English text."""
    code = lang if lang in LANGS else DEFAULT_LANG
    folder = str(config_dir())
    base = _messages(DEFAULT_LANG, folder)
    if code == DEFAULT_LANG:
        return dict(base)
    return {**base, **_messages(code, folder)}
