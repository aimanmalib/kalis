"""Owner's Condense install page (tools/condense_page.py, ADR 0008)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from kalis import config

TOOL = Path(__file__).resolve().parent.parent / "tools" / "condense_page.py"
SECRET = "pw-must-not-appear"


def load_tool():
    spec = importlib.util.spec_from_file_location("condense_page", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def page_html() -> str:
    tool = load_tool()
    page = config.load_json("condense.json")
    return tool.render(config.load_json("kalis.json"), page, "abc1234", {k: "x" for k in page["kafka_env_keys"]})


def test_env_file_keeps_only_named_keys(tmp_path: Path) -> None:
    tool = load_tool()
    env = tmp_path / "kafka.env"
    env.write_text(f"KAFKA_SASL_USERNAME=team\nKAFKA_SASL_PASSWORD={SECRET}\n", encoding="utf-8")
    got = tool.read_env_keys(env, ["KAFKA_SASL_USERNAME", "KAFKA_BOOTSTRAP_SERVERS"])
    assert got["KAFKA_SASL_USERNAME"] == "team"
    assert SECRET not in "".join(got.values()) and "KAFKA_SASL_PASSWORD" not in got
    assert got["KAFKA_BOOTSTRAP_SERVERS"].startswith("isi dari")


def test_every_used_topic_is_on_the_page(page_html: str) -> None:
    kafka = config.load_json("kalis.json")["kafka"]
    for short in ["raw", *kafka["create"]]:
        assert f"<code>{kafka['team_prefix']}{kafka['topics'][short]}</code>" in page_html


def block_html(page_html: str, app: str, mode: str) -> str:
    return page_html.split(f"<code>{app}</code>, MODE={mode}</h3>", 1)[1].split("\n  </div>", 1)[0]


def test_five_blocks_three_applications(page_html: str) -> None:
    """PJ2 / ADR 0017: one repo published as Input Connector, Transform and Output Connector; five blocks on the canvas."""
    page = config.load_json("condense.json")
    kinds = {app["publish_as"] for app in page["applications"]}
    assert kinds == {"Input Connector", "Transform", "Output Connector"}
    assert len({app["name"] for app in page["applications"]}) == len(page["applications"])
    assert all(app["name"] == app["name"].lower() for app in page["applications"])
    for app in page["applications"]:
        assert f'<span class="k">Publish as</span><code>{app["publish_as"]}</code>' in page_html
        assert f'<span class="k">Application Name</span><code>{app["name"]}</code>' in page_html
    modes = [b["mode"] for b in page["blocks"]]
    assert sorted(modes) == sorted(["generator", "inject", "correct", "naive", "relay"])
    assert modes[-1] == "generator" and modes[0] == "relay"  # consumers listen before the first record is written
    for block in page["blocks"]:
        assert block["app"] in {app["name"] for app in page["applications"]}
        assert f'<span class="k">MODE</span><code>{block["mode"]}</code>' in block_html(page_html, block["app"], block["mode"])


def test_block_topics_match_the_kafka_wiring(page_html: str) -> None:
    """Canvas lines are drawn from the topic fields, so every block's topics must be the ones the code uses."""
    cfg = config.load_json("kalis.json")
    kafka, pre = cfg["kafka"], cfg["kafka"]["team_prefix"]
    for block in config.load_json("condense.json")["blocks"]:
        html = block_html(page_html, block["app"], block["mode"])
        if block["mode"] == "relay":
            for short in kafka["relay"]["topics"]:
                assert f'Input Topic</span><code>{pre}{kafka["topics"][short]}</code>' in html
            assert "Output Topic" not in html
            continue
        wiring = kafka["modes"][block["mode"]]
        if wiring.get("in"):
            assert f'Input Topic</span><code>{pre}{kafka["topics"][wiring["in"]]}</code>' in html
        assert f'Output Topic</span><code>{pre}{kafka["topics"][wiring["out"]]}</code>' in html
        for key, value in block["env"].items():
            assert f'<span class="k">{key}</span><code>{value}</code>' in html


def test_every_block_output_feeds_a_later_reader() -> None:
    """Each topic a block writes is read by another block, so the canvas draws one connected pipeline."""
    cfg = config.load_json("kalis.json")
    tool = load_tool()
    blocks = config.load_json("condense.json")["blocks"]
    reads = {t for b in blocks for t in tool.block_topics(cfg, b["mode"])[0]}
    for block in blocks:
        out = tool.block_topics(cfg, block["mode"])[1]
        assert out is None or out in reads


def test_passwords_are_named_never_given(page_html: str) -> None:
    page = config.load_json("condense.json")
    visible = page_html.split("<script>")[0]
    for block in page["blocks"]:
        for name in block["passwords"]:
            assert name in page["passwords"]
            assert f'<span class="k">{name} (jenis Password)</span>' in block_html(page_html, block["app"], block["mode"])
    relay = next(b for b in page["blocks"] if b["mode"] == "relay")
    assert "KALIS_INGEST_TOKEN" in relay["passwords"]
    assert f"<code>{page['host']['token']}</code>" in visible  # where the owner reads it, not the token itself


def test_fallback_and_host_commands_on_the_page(page_html: str) -> None:
    visible = page_html.split("<script>")[0]
    for gone in ("Split", "/ingest/", "Webhook", "1 partition", "GitHub"):
        assert gone not in visible
    page = config.load_json("condense.json")
    assert f"<code>{page['git']['sign_in_as']}</code>" in visible and f"<code>{page['git']['repo']}</code>" in visible
    for cmd in page["host"].values():
        assert f"<code>{cmd}</code>" in visible
    for key, value in page["env_extra"].items():
        assert f'<span class="k">{key}</span><code>{value}</code>' in visible
    assert visible.index(f"<code>{page['host']['stop']}</code>") < visible.index(f"<code>{page['host']['fleet']}</code>")


def test_no_storage_and_copy_by_exec_command(page_html: str) -> None:
    assert "localStorage" not in page_html and "sessionStorage" not in page_html
    assert "document.execCommand('copy')" in page_html
    assert "http://" not in page_html and "<link" not in page_html  # nothing loaded from outside the file


def test_no_password_and_no_leftover_placeholders(page_html: str) -> None:
    assert "KAFKA_SASL_PASSWORD" in page_html and SECRET not in page_html
    assert re.search(r"\$[a-z_]+", page_html.split("<script>")[0]) is None
    for block in config.load_json("condense.json")["blocks"]:
        assert f"<code>{block['mode']}</code>" in page_html


def test_every_copy_button_has_a_value(page_html: str) -> None:
    buttons = page_html.count('class="copy"')
    assert buttons == len(re.findall(r'<code>[^<]+</code><button type="button" class="copy">', page_html))
    assert buttons > 40


def test_step_count_matches_the_meter(page_html: str) -> None:
    steps = page_html.count('<li class="step">')
    assert steps == len(config.load_json("condense.json")["minutes"])
    assert f"0 daripada {steps} langkah siap" in page_html
