"""The image builds without a package index: every runtime pin has one hash-checked wheel in deploy/vendor (ADR 0016)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("vendor_wheels", ROOT / "tools" / "vendor_wheels.py")
vendor_wheels = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vendor_wheels)


def test_every_pin_has_one_locked_wheel():
    assert vendor_wheels.check() == []


def test_runtime_pins_match_the_lock():
    lock = (ROOT / "uv.lock").read_text()
    pins = vendor_wheels.parse_requirements((ROOT / "deploy" / "requirements.txt").read_text())
    assert {"confluent-kafka", "fastapi", "uvicorn"} <= set(pins)
    for name, (version, hashes) in pins.items():
        assert re.search(rf'name = "{re.escape(name)}"\nversion = "{re.escape(version)}"', lock), name
        assert hashes, name


def test_check_reports_a_tampered_wheel(tmp_path):
    reqs = tmp_path / "requirements.txt"
    reqs.write_text("demo==1.0 \\\n    --hash=sha256:" + "0" * 64 + "\nother==2.0 \\\n    --hash=sha256:" + "1" * 64 + "\n")
    (tmp_path / "demo-1.0-py3-none-any.whl").write_bytes(b"not the locked bytes")
    problems = vendor_wheels.check(reqs, tmp_path)
    assert any("demo-1.0" in p and "sha256" in p for p in problems)
    assert any(p.startswith("other:") for p in problems)


def test_dockerfile_installs_from_vendor_only():
    text = (ROOT / "Dockerfile").read_text()
    run_lines = " ".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert "--no-index" in run_lines and "--require-hashes" in run_lines and "/tmp/vendor" in run_lines
    assert not re.search(r"\buv\b", run_lines), "the image must not install or call uv"
    ignore = (ROOT / ".dockerignore").read_text().splitlines()
    assert "!deploy/vendor/" in ignore and "!deploy/requirements.txt" in ignore
