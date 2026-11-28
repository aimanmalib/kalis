"""docs/architecture.svg is drawn from config by tools/architecture_svg.py (PJ5 d, ADR 0021)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("architecture_svg", ROOT / "tools" / "architecture_svg.py")
arch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(arch)


def test_committed_diagram_matches_config():
    assert (ROOT / "docs/architecture.svg").read_text(encoding="utf-8") == arch.render(arch.model(), arch.palette())


def test_every_block_and_topic_is_drawn():
    m = arch.model()
    svg = arch.render(m, arch.palette())
    condense = json.loads((ROOT / "config/condense.json").read_text(encoding="utf-8"))
    for block in condense["blocks"]:
        assert f">{block['mode']}</text>" in svg
    for topic in m["topics"] + [m["raw"]]:
        assert f">{topic}</text>" in svg
    assert ("correct", "kalis_injected", "") not in m["edges"]  # direction comes from kalis.json modes
    assert ("kalis_injected", "correct", "") in m["edges"]


def test_frame_follows_blocks_on():
    m = arch.model()
    labels = m["d"]
    host = arch.render({**m, "on": "host"}, arch.palette())
    condense = arch.render({**m, "on": "condense"}, arch.palette())
    assert labels["host_blocks"] in host and labels["workspace"] not in host
    assert labels["workspace"] in condense and labels["host_blocks"] not in condense
    assert "until the Condense install" in arch.describe({**m, "on": "host"})
