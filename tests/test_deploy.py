"""Deploy files (P2b): container limits and names, proxy route, share-card meta, and the uptime watch."""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import re
import subprocess
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kalis import config
from kalis.web.app import create_app

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"


def test_compose_limits_and_prefixed_names():
    text = (DEPLOY / "compose.yaml").read_text()
    cpus = float(re.search(r"^\s+cpus:\s*([0-9.]+)", text, re.M).group(1))
    assert cpus <= 0.5
    services = re.findall(r"^  ([a-z0-9-]+):\n", text.split("services:")[1].split("\nvolumes:")[0], re.M)
    assert services and all(s.startswith("kalis-") for s in services)
    assert "container_name: kalis-web" in text and "read_only: true" in text
    assert "KALIS_ENV_FILE" in text  # the ingest token reaches the container as environment from a host file


def test_route_compresses_but_not_the_live_stream():
    text = (DEPLOY / "traefik.yaml.tmpl").read_text()
    assert "compress:" in text and "text/event-stream" in text
    assert "url: http://kalis-web:8000" in text
    assert str(config.load_json("web.json")["port"]) in text


def test_host_values_are_not_tracked():
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    assert "deploy/hos.env" in ignored and "deploy/.uptime-state*" in ignored


def test_share_card_meta_is_absolute_and_assets_are_versioned(tmp_path):
    web = config.load_json("web.json")
    body = TestClient(create_app(token="t" * 32, state_dir=tmp_path)).get("/").text
    image = re.search(r'property="og:image" content="([^"]+)"', body).group(1)
    png = ROOT / "static" / web["share_image"].removeprefix("/static/")
    card = hashlib.sha256(png.read_bytes()).hexdigest()[:10]
    assert image == f"{web['public_url'].rstrip('/')}{web['share_image']}?v={card}" and image.startswith("https://")
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and png.stat().st_size <= 300 * 1024
    digest = hashlib.sha256(b"".join((ROOT / "static" / n).read_bytes() for n in web["asset_files"])).hexdigest()[:10]
    assert f"/static/app.css?v={digest}" in body and f"/static/app.js?v={digest}" in body
    assert 'name="twitter:card" content="summary_large_image"' in body


class _Flaky(http.server.BaseHTTPRequestHandler):
    status = 200
    health: bytes = b""  # body of /api/health (last_post per stream, epoch ms)

    def do_GET(self):  # noqa: N802
        self.send_response(type(self).status)
        self.end_headers()
        if self.path == config.load_json("web.json")["uptime"]["fresh_path"]:
            self.wfile.write(type(self).health)

    def log_message(self, *args):
        pass


@pytest.fixture()
def site():
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Flaky)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()


def _run(tmp_path, url, now):
    notify = tmp_path / "notify.sh"
    notify.write_text(f'#!/bin/sh\necho "$2 $1" >> {tmp_path}/sent\n')
    notify.chmod(0o755)
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "UPTIME_URL": url,
           "UPTIME_STATE": str(tmp_path / "state"), "UPTIME_NOTIFY": str(notify), "UPTIME_NOW": str(now),
           "UPTIME_NO_CRONTAB": "1"}
    subprocess.run(["bash", str(DEPLOY / "uptime.sh")], env=env, check=True, capture_output=True, timeout=60)
    sent = tmp_path / "sent"
    return sent.read_text().splitlines() if sent.exists() else []


def test_uptime_warns_once_after_two_failures_then_recovers(tmp_path, site):
    url = f"http://127.0.0.1:{site.server_port}"
    now = 1_796_000_000  # 2026-11-30, inside the watch window
    _Flaky.status = 500
    try:
        assert _run(tmp_path, url, now) == []
        assert [x.split()[0] for x in _run(tmp_path, url, now + 300)] == ["warn"]
        assert len(_run(tmp_path, url, now + 600)) == 1  # still down: no second warning
        _Flaky.status = 200
        assert [x.split()[0] for x in _run(tmp_path, url, now + 900)] == ["warn", "info"]
    finally:
        _Flaky.status = 200


def test_uptime_stops_after_end_date(tmp_path, site):
    _Flaky.status = 500
    try:
        late = 1_797_000_000  # 2026-12-11, after uptime.until
        url = f"http://127.0.0.1:{site.server_port}"
        assert _run(tmp_path, url, late) == [] and _run(tmp_path, url, late + 300) == []
        assert not (tmp_path / "state").exists()
    finally:
        _Flaky.status = 200


def _health(now_s: int, age_s: int | None) -> bytes:
    streams = config.load_json("web.json")["uptime"]["fresh_streams"]
    last = {s: None if age_s is None else (now_s - age_s) * 1000 for s in streams}
    return json.dumps({"devices": [], "counts": {}, "last_post": last}).encode()


def test_uptime_warns_once_on_stale_data_then_recovers(tmp_path, site):
    """A frozen map still answers 200 (PRAHANTAR 5a: generator exited, last_post 2,430 s old, no warning)."""
    url = f"http://127.0.0.1:{site.server_port}"
    now = 1_796_000_000
    limit = config.load_json("web.json")["uptime"]["fresh_s"]
    try:
        _Flaky.health = _health(now, limit + 180)
        assert _run(tmp_path, url, now) == []
        sent = _run(tmp_path, url, now + 300)
        assert [x.split()[0] for x in sent] == ["warn"] and "frozen" in sent[0]
        _Flaky.health = _health(now + 600, limit + 300)
        assert len(_run(tmp_path, url, now + 600)) == 1  # still stale: no second warning
        _Flaky.health = _health(now + 900, 5)
        assert [x.split()[0] for x in _run(tmp_path, url, now + 900)] == ["warn", "info"]
    finally:
        _Flaky.health = b""


def test_uptime_fresh_data_and_missing_stream(tmp_path, site):
    url = f"http://127.0.0.1:{site.server_port}"
    now = 1_796_000_000
    try:
        for t in (now, now + 300):
            _Flaky.health = _health(t, 10)
            assert _run(tmp_path, url, t) == []
        _Flaky.health = _health(now, None)  # a stream that never posted counts as stale
        assert _run(tmp_path, url, now + 600) == []
        assert [x.split()[0] for x in _run(tmp_path, url, now + 900)] == ["warn"]
    finally:
        _Flaky.health = b""
