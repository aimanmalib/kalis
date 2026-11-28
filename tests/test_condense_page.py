"""Owner's Condense install page (tools/condense_page.py, ADR 0008)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from kalis import config

TOOL = Path(__file__).resolve().parent.parent / "tools" / "condense_page.py"
TOKEN = "test-token-abc_123"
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
    return tool.render(config.load_json("kalis.json"), page, TOKEN, "abc1234", {k: "x" for k in page["kafka_env_keys"]})


def test_env_file_keeps_only_named_keys(tmp_path: Path) -> None:
    tool = load_tool()
    env = tmp_path / "kafka.env"
    env.write_text(f"KAFKA_SASL_USERNAME=team\nKAFKA_SASL_PASSWORD={SECRET}\n", encoding="utf-8")
    got = tool.read_env_keys(env, ["KAFKA_SASL_USERNAME", "KAFKA_BOOTSTRAP_SERVERS"])
    assert got["KAFKA_SASL_USERNAME"] == "team"
    assert SECRET not in "".join(got.values()) and "KAFKA_SASL_PASSWORD" not in got
    assert got["KAFKA_BOOTSTRAP_SERVERS"].startswith("isi dari")


def test_every_topic_from_config_is_on_the_page(page_html: str) -> None:
    kafka = config.load_json("kalis.json")["kafka"]
    for short in kafka["topics"].values():
        assert f"<code>{kafka['team_prefix']}{short}</code>" in page_html


def test_token_only_inside_output_urls(page_html: str) -> None:
    page = config.load_json("condense.json")
    assert page_html.count(TOKEN) == len(page["outputs"])
    for out in page["outputs"]:
        assert f"{page['ingest_base']}/{TOKEN}/{out['stream']}</code>" in page_html


def test_no_storage_and_copy_by_exec_command(page_html: str) -> None:
    assert "localStorage" not in page_html and "sessionStorage" not in page_html
    assert "document.execCommand('copy')" in page_html
    assert "http://" not in page_html and "<link" not in page_html  # nothing loaded from outside the file


def test_no_password_and_no_leftover_placeholders(page_html: str) -> None:
    assert "KAFKA_SASL_PASSWORD" in page_html
    assert re.search(r"\$[a-z_]+", page_html.split("<script>")[0]) is None
    for mode in config.load_json("condense.json")["transforms"]:
        assert f"<code>{mode}</code>" in page_html


def test_every_copy_button_has_a_value(page_html: str) -> None:
    buttons = page_html.count('class="copy"')
    assert buttons == len(re.findall(r'<code>[^<]+</code><button type="button" class="copy">', page_html))
    assert buttons > 20


def test_bad_token_refused() -> None:
    tool = load_tool()
    with pytest.raises(ValueError):
        tool.render(config.load_json("kalis.json"), config.load_json("condense.json"), "a b", "x", {})
