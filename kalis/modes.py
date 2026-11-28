"""MODE -> entry point. One image, one entry (`python -m kalis`), five roles (PRD 4.8)."""

from __future__ import annotations

import importlib
from collections.abc import Callable

MODES = ("generator", "inject", "correct", "naive", "web")

# module:function for each mode; a mode is listed here once its slice lands.
ENTRY_POINTS: dict[str, str] = {
    "generator": "kalis.stream:run_generator",
    "inject": "kalis.stream:run_inject",
    "correct": "kalis.stream:run_correct",
    "naive": "kalis.stream:run_naive",
    "web": "kalis.web.app:run_web",
}


class ModeError(Exception):
    pass


def resolve(mode: str | None) -> Callable[[], int | None]:
    if not mode:
        raise ModeError(f"MODE is not set; expected one of: {', '.join(MODES)}")
    if mode not in MODES:
        raise ModeError(f"unknown MODE={mode!r}; expected one of: {', '.join(MODES)}")
    target = ENTRY_POINTS.get(mode)
    if target is None:
        raise ModeError(f"MODE={mode} is not built yet")
    module, func = target.split(":")
    return getattr(importlib.import_module(module), func)
