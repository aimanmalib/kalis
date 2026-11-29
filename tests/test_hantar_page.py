"""Owner's submission page (tools/hantar_page.py, ADR 0015)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from kalis import config

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "hantar_page.py"

SAMPLE = """# Title

Intro with no slot.

## Short description

One two three.

## How I used Condense

Pick: <<TBD condense-version>>

### Five blocks

All in Condense.

### Three transforms

Some in Condense.

## Links

- Video: <<TBD youtube-url>>
"""


def load_tool():
    spec = importlib.util.spec_from_file_location("hantar_page", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_sections_split_on_headings() -> None:
    texts = load_tool().sections(SAMPLE)
    assert texts["Short description"] == "One two three."
    assert texts["How I used Condense"] == "Pick: <<TBD condense-version>>"
    assert texts["How I used Condense/Five blocks"] == "All in Condense."
    assert texts["How I used Condense/Three transforms"] == "Some in Condense."
    assert "Title" not in texts


def test_open_slots_listed() -> None:
    assert load_tool().open_slots(SAMPLE) == ["condense-version", "youtube-url"]
    assert load_tool().open_slots("no slot here") == []


def test_joined_sources() -> None:
    texts = {"A": "first", "B/C": "second"}
    assert load_tool().resolve("md:A+md:B/C", texts, "x")[0] == "first\n\nsecond"


def test_prd_headings_kept() -> None:
    """The project-brief headings stay in the text file next to the form's own sections."""
    texts = load_tool().sections((ROOT / config.load_json("hantar.json")["text_file"]).read_text(encoding="utf-8"))
    for heading in ("Tagline", "Summary", "Description", "How we used Condense", "Built with", "AI disclosure", "Links"):
        assert heading in texts, heading
    assert len(texts["Tagline"]) <= 140 and len(texts["Summary"].split()) <= 150


def test_every_form_source_exists_in_the_real_text() -> None:
    """A renamed heading in HANTAR.md must not silently drop a form field."""
    tool = load_tool()
    page = config.load_json("hantar.json")
    texts = tool.sections((ROOT / page["text_file"]).read_text(encoding="utf-8"))
    for field in page["form"]:
        value, _ = tool.resolve(field["source"], texts, "f" * 40)
        assert value.strip(), field["label"]


@pytest.fixture(scope="module")
def page_html() -> str:
    tool = load_tool()
    page = config.load_json("hantar.json")
    text = (ROOT / page["text_file"]).read_text(encoding="utf-8")
    return tool.render(page, text, "0123456789abcdef0123456789abcdef01234567", "28 Nov 2026 23:00 MYT")


def test_page_is_complete_and_self_contained(page_html: str) -> None:
    assert "$" not in re.sub(r"<script>.*?</script>", "", page_html, flags=re.S)
    assert "0123456789abcdef0123456789abcdef01234567" in page_html
    assert page_html.count('<li class="step">') == len(config.load_json("hantar.json")["minutes"])
    for banned in ("localStorage", "sessionStorage", "<link ", "src=\"http"):
        assert banned not in page_html
    assert "document.execCommand('copy')" in page_html


def test_every_form_field_rendered(page_html: str) -> None:
    for field in config.load_json("hantar.json")["form"]:
        assert field["label"].replace("(", "") in page_html.replace("(", "")


def test_open_slots_flagged(page_html: str) -> None:
    text = (ROOT / config.load_json("hantar.json")["text_file"]).read_text(encoding="utf-8")
    slots = load_tool().open_slots(text)
    if slots:
        assert f"Belum sedia: {len(slots)} slot kosong" in page_html
    else:
        assert "Teks sedia" in page_html


def test_no_secret_shaped_values(page_html: str) -> None:
    assert not re.search(r"(?i)(password|token)\s*[=:]\s*\S{8,}", page_html)
    assert "KAFKA_SASL_PASSWORD" not in page_html


def test_refuses_uncommitted_tree(monkeypatch, tmp_path, capsys) -> None:
    """Regression: the page was rendered before the last commit and printed a stale commit id."""
    tool = load_tool()
    monkeypatch.setattr(tool, "git", lambda *a: " M docs/hantar/HANTAR.md" if a[0] == "status" else "f" * 40)
    out = tmp_path / "page.html"
    assert tool.main(["--out", str(out)]) == 1
    assert not out.exists()
    assert "uncommitted" in capsys.readouterr().err
    assert tool.main(["--out", str(out), "--allow-dirty"]) == 0
    assert "belum dikomit" in out.read_text(encoding="utf-8")


def test_renders_clean_tree(monkeypatch, tmp_path) -> None:
    tool = load_tool()
    monkeypatch.setattr(tool, "git", lambda *a: "unknown" if a[0] == "status" else "e" * 40)
    out = tmp_path / "page.html"
    assert tool.main(["--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "e" * 40 in text and "belum dikomit" not in text


def test_repo_about_values_valid_for_github() -> None:
    """GitHub limits: description 350 chars, topics lowercase letters/digits/hyphens, 50 chars, at most 20."""
    about = config.load_json("hantar.json")["repo_about"]
    assert 0 < len(about["description"]) <= 350 and "\n" not in about["description"]
    assert about["website"].startswith("https://")
    topics = about["topics"]
    assert 3 <= len(topics) <= 20 and len(set(topics)) == len(topics)
    for t in topics:
        assert re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", t), t


def test_repo_about_rendered(page_html: str) -> None:
    about = config.load_json("hantar.json")["repo_about"]
    assert about["description"] in page_html and "About: Website" in page_html
    for t in about["topics"]:
        assert f"<code>{t}</code>" in page_html


def test_heading_source_keeps_the_section_name() -> None:
    texts = {"Challenges": "hard", "Next steps": "more"}
    value = load_tool().resolve("mdh:Challenges+mdh:Next steps", texts, "x")[0]
    assert value == "Challenges\n\nhard\n\nNext steps\n\nmore"


def test_limited_fields_fit_the_real_text() -> None:
    """The form rejects text over a field's limit (one-line description 150, the reuse answer's Other box 1000, measured in the
    live form); the real text must fit every `max`."""
    tool = load_tool()
    page = config.load_json("hantar.json")
    texts = tool.sections((ROOT / page["text_file"]).read_text(encoding="utf-8"))
    limited = [f for f in page["form"] if "max" in f]
    assert any(f["max"] == page["one_line_max"] for f in limited)
    for field in limited:
        value = tool.resolve(field["source"], texts, "f" * 40)[0]
        if field.get("one_line_join"):  # a one-line box (the reuse question's "Other"): line breaks become spaces when pasted
            value = " ".join(value.split())
        assert 0 < len(value) <= field["max"] and "\n" not in value, field["label"]


def test_over_limit_value_is_flagged() -> None:
    out = load_tool().block("One line", "x" * 151, limit=150)
    assert "TERLALU PANJANG" in out and "tbd" in out


def test_one_condense_version_only() -> None:
    """After the install every block runs in Condense: the text keeps one version, and no slot asks which one."""
    page = config.load_json("hantar.json")
    text = (ROOT / page["text_file"]).read_text(encoding="utf-8")
    assert "three transforms" not in text and "condense-version" not in text
    assert "five" in load_tool().sections(text)["How we used Condense"]


def test_form_link_and_zip_step_rendered(page_html: str) -> None:
    page = config.load_json("hantar.json")
    assert page["form_url"] in page_html and page["zip"]["name"] in page_html
    assert "Borang Google" not in page_html


def test_zip_holds_the_listed_files_and_is_stable(tmp_path) -> None:
    import zipfile

    tool = load_tool()
    spec = config.load_json("hantar.json")["zip"]
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    tool.write_zip(spec, a)
    tool.write_zip(spec, b)
    assert a.read_bytes() == b.read_bytes()
    names = zipfile.ZipFile(a).namelist()
    assert names == [f"Kalis/{Path(f).name}" for f in spec["files"]]
    for rel in spec["files"]:
        assert zipfile.ZipFile(a).read(f"Kalis/{Path(rel).name}") == (ROOT / rel).read_bytes()
