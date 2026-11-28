"""Refresh deploy/requirements.txt and deploy/vendor/ from uv.lock, so the image builds without a package index.

Run after any change to uv.lock:  uv run --frozen python tools/vendor_wheels.py  (pip comes from `uvx pip`)
Downloads Linux x86_64 CPython 3.12 wheels only (the Condense and host builders), each checked against the lock's sha256.
`--check` only verifies that every pinned requirement has exactly one matching wheel (no network).
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQS = ROOT / "deploy" / "requirements.txt"
VENDOR = ROOT / "deploy" / "vendor"
PLATFORMS = ("manylinux_2_28_x86_64", "manylinux_2_17_x86_64", "manylinux2014_x86_64")

_PIN = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)")
_HASH = re.compile(r"--hash=sha256:([0-9a-f]{64})")


def parse_requirements(text: str) -> dict[str, tuple[str, set[str]]]:
    """Map normalised name -> (version, allowed sha256 set) from a hashed requirements file."""
    pins: dict[str, tuple[str, set[str]]] = {}
    current: str | None = None
    for line in text.splitlines():
        m = _PIN.match(line)
        if m:
            current = _norm(m.group(1))
            pins[current] = (m.group(2), set())
        for h in _HASH.findall(line):
            if current is not None:
                pins[current][1].add(h)
    return pins


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def wheel_name(path: Path) -> tuple[str, str]:
    name, version = path.name.split("-")[:2]
    return _norm(name), version


def check(reqs: Path = REQS, vendor: Path = VENDOR) -> list[str]:
    """Return a list of problems (empty = every pin has one wheel with a locked hash, and no extra wheels)."""
    pins = parse_requirements(reqs.read_text())
    problems: list[str] = []
    seen: set[str] = set()
    for whl in sorted(vendor.glob("*.whl")):
        name, version = wheel_name(whl)
        if name not in pins:
            problems.append(f"{whl.name}: not in requirements")
            continue
        want_version, hashes = pins[name]
        digest = hashlib.sha256(whl.read_bytes()).hexdigest()
        if version != want_version or digest not in hashes:
            problems.append(f"{whl.name}: version or sha256 not in the lock")
        if name in seen:
            problems.append(f"{whl.name}: second wheel for {name}")
        seen.add(name)
    problems += [f"{name}: no wheel in {vendor.name}/" for name in sorted(set(pins) - seen)]
    return problems


def refresh() -> None:
    subprocess.run(
        ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--format", "requirements-txt",
         "-o", str(REQS.relative_to(ROOT))],
        cwd=ROOT, check=True, stdout=subprocess.DEVNULL,
    )
    for old in VENDOR.glob("*.whl"):
        old.unlink()
    VENDOR.mkdir(parents=True, exist_ok=True)
    cmd = ["uvx", "pip", "download", "-q", "--only-binary=:all:", "--implementation", "cp",
           "--python-version", "3.12", "--abi", "cp312", "--abi", "abi3", "--abi", "none", "--require-hashes",
           "-r", str(REQS), "-d", str(VENDOR)]
    for platform in PLATFORMS:
        cmd += ["--platform", platform]
    subprocess.run(cmd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="verify only, no network")
    args = parser.parse_args()
    if not args.check:
        refresh()
    problems = check()
    for p in problems:
        print(p, file=sys.stderr)
    print(f"{len(parse_requirements(REQS.read_text()))} pins, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
