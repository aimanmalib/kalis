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


def test_transform_topics_match_the_kafka_wiring(page_html: str) -> None:
    cfg = config.load_json("kalis.json")
    for mode in config.load_json("condense.json")["transforms"]:
        wiring = cfg["kafka"]["modes"][mode]
        block = page_html.split(f"MODE={mode}</h3>", 1)[1].split("</div>\n  </div>", 1)[0]
        assert f"<code>{cfg['kafka']['team_prefix']}{cfg['kafka']['topics'][wiring['in']]}</code>" in block
        assert f"<code>{cfg['kafka']['team_prefix']}{cfg['kafka']['topics'][wiring['out']]}</code>" in block


def test_path_b_shape_no_split_no_http_output_no_token(page_html: str) -> None:
    """The workspace has no Split Utility and no HTTP output (kit notes, ADR 0012); the relay stays on the host."""
    visible = page_html.split("<script>")[0]
    for gone in ("Split", "/ingest", "Webhook", "1 partition", "GitHub"):
        assert gone not in visible
    page = config.load_json("condense.json")
    assert f"<code>{page['git']['sign_in_as']}</code>" in visible and f"<code>{page['git']['repo']}</code>" in visible
    assert f"<code>{page['host']['stop']}</code>" in visible and f"<code>{page['host']['fleet']}</code>" in visible
    for key, value in page["env_extra"].items():
        assert f'<span class="k">{key}</span><code>{value}</code>' in visible


def test_no_storage_and_copy_by_exec_command(page_html: str) -> None:
    assert "localStorage" not in page_html and "sessionStorage" not in page_html
    assert "document.execCommand('copy')" in page_html
    assert "http://" not in page_html and "<link" not in page_html  # nothing loaded from outside the file


def test_no_password_and_no_leftover_placeholders(page_html: str) -> None:
    assert "KAFKA_SASL_PASSWORD" in page_html and SECRET not in page_html
    assert re.search(r"\$[a-z_]+", page_html.split("<script>")[0]) is None
    for mode in config.load_json("condense.json")["transforms"]:
        assert f"<code>{mode}</code>" in page_html


def test_every_copy_button_has_a_value(page_html: str) -> None:
    buttons = page_html.count('class="copy"')
    assert buttons == len(re.findall(r'<code>[^<]+</code><button type="button" class="copy">', page_html))
    assert buttons > 20


def test_step_count_matches_the_meter(page_html: str) -> None:
    steps = page_html.count('<li class="step">')
    assert steps == len(config.load_json("condense.json")["minutes"])
    assert f"0 daripada {steps} langkah siap" in page_html
