"""The built image against a throwaway local Redpanda broker (marker `io`).

Each role runs as a container between real topics; its output must equal the same role run in-process over the same input,
message for message (counts per kind are logged). The broker keeps its data in tmpfs and is removed with `docker rm -fv`.
Run: `uv run --frozen pytest -q -m io -s` after building `KALIS_IMAGE` (default `kalis:dev`).
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
import uuid
from collections import Counter
from itertools import islice

import pytest

from kalis import stream

pytestmark = pytest.mark.io

REDPANDA = os.environ.get("KALIS_REDPANDA_IMAGE", "docker.redpanda.com/redpandadata/redpanda:v24.2.18")
IMAGE = os.environ.get("KALIS_IMAGE", "kalis:dev")
N_INPUT = int(os.environ.get("KALIS_IO_RECORDS", "3000"))
CPUS = "0.75"
TOPICS = ("kalis_raw", "kalis_injected", "kalis_disturbed", "kalis_out", "kalis_naive_out")


def _docker(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check, timeout=300)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def broker():
    if shutil.which("docker") is None or _docker("image", "inspect", IMAGE, check=False).returncode != 0:
        pytest.skip(f"docker or image {IMAGE} not available")
    from confluent_kafka.admin import AdminClient, NewTopic

    port = _free_port()
    name = f"kalis-uji-rp-{uuid.uuid4().hex[:8]}"
    _docker("run", "-d", "--name", name, "--cpus", CPUS, "--tmpfs", "/var/lib/redpanda/data:uid=101,gid=101,mode=0750",
            "-p", f"127.0.0.1:{port}:{port}", REDPANDA, "redpanda", "start", "--mode", "dev-container", "--smp", "1",
            "--memory", "512M", "--overprovisioned", "--kafka-addr", f"0.0.0.0:{port}",
            "--advertise-kafka-addr", f"127.0.0.1:{port}")
    try:
        bootstrap = f"127.0.0.1:{port}"
        admin = AdminClient({"bootstrap.servers": bootstrap})
        deadline = time.monotonic() + 90
        while True:
            try:
                if admin.list_topics(timeout=3).brokers:
                    break
            except Exception:  # noqa: BLE001 - broker still starting
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("redpanda did not start")
            time.sleep(1)
        for fut in admin.create_topics([NewTopic(t, 1, 1) for t in TOPICS]).values():
            fut.result(30)
        yield {"name": name, "bootstrap": bootstrap}
    finally:
        _docker("rm", "-fv", name, check=False)


def _produce(bootstrap: str, topic: str, lines: list[str]) -> None:
    from confluent_kafka import Producer

    p = Producer({"bootstrap.servers": bootstrap})
    for line in lines:
        p.produce(topic, value=line.encode("utf-8"))
        p.poll(0)
    assert p.flush(30) == 0


def _consume(bootstrap: str, topic: str, expect: int) -> list[dict]:
    from confluent_kafka import Consumer

    c = Consumer({"bootstrap.servers": bootstrap, "group.id": f"uji-{uuid.uuid4().hex[:6]}",
                  "auto.offset.reset": "earliest"})
    c.subscribe([topic])
    got: list[dict] = []
    deadline = time.monotonic() + 60
    while len(got) < expect and time.monotonic() < deadline:
        msg = c.poll(1.0)
        if msg is not None and msg.error() is None:
            got.append(json.loads(msg.value()))
    extra_until = time.monotonic() + 3  # anything beyond the expected count must show up as a mismatch
    while time.monotonic() < extra_until:
        msg = c.poll(0.5)
        if msg is not None and msg.error() is None:
            got.append(json.loads(msg.value()))
    c.close()
    return got


def _run_role(broker: dict, mode: str) -> str:
    """The role in the image, sharing the broker's network namespace, until it has been idle for a few seconds."""
    r = _docker("run", "--rm", "--cpus", CPUS, "--network", f"container:{broker['name']}", "-e", f"MODE={mode}",
                "-e", f"KAFKA_BOOTSTRAP_SERVERS={broker['bootstrap']}", "-e", "KALIS_IDLE_EXIT_S=8", "-e", "SEED=1",
                IMAGE, check=False)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stderr


def _comparable(objs: list[dict]) -> list[dict]:
    """Quarantine envelopes carry the wall clock; everything else must match exactly."""
    return [{**o, "ts_emit": None} if o.get("kind") == "quarantine" else o for o in objs]


def test_roles_through_kafka_match_in_process(broker):
    os.environ.pop("KAFKA_BOOTSTRAP_SERVERS", None)
    raw = [stream.encode(o) for o in islice(stream.role_generator(()), N_INPUT)]
    _produce(broker["bootstrap"], "kalis_raw", raw)

    log = _run_role(broker, "inject")
    want_inj = list(stream.role_inject(raw))
    got_inj = _consume(broker["bootstrap"], "kalis_injected", len(want_inj))
    assert _comparable(got_inj) == _comparable(want_inj), log[-500:]
    print("inject", len(raw), "in ->", dict(Counter(o["kind"] for o in got_inj)))

    # what Condense's Split Utility does: records only (truth and labels never reach the corrector)
    disturbed = [stream.encode(o) for o in got_inj if o["kind"] == "record"]
    _produce(broker["bootstrap"], "kalis_disturbed", disturbed)
    for mode, topic, role in (("correct", "kalis_out", stream.role_correct),
                              ("naive", "kalis_naive_out", stream.role_naive)):
        log = _run_role(broker, mode)
        want = list(role(disturbed))
        got = _consume(broker["bootstrap"], topic, len(want))
        assert _comparable(got) == _comparable(want), log[-500:]
        print(mode, len(disturbed), "in ->", dict(Counter(o["kind"] for o in got)))
