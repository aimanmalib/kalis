"""`python -m kalis`: read MODE from the environment and run that role."""

from __future__ import annotations

import os
import sys

from kalis.modes import ModeError, resolve


def main() -> int:
    try:
        run = resolve(os.environ.get("MODE", "").strip().lower())
    except ModeError as err:
        print(f"kalis: {err}", file=sys.stderr)
        return 2
    return int(run() or 0)


if __name__ == "__main__":
    sys.exit(main())
