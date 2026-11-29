"""Every number in the public submission text (docs/hantar/HANTAR.md) and in the README results section comes from
docs/MEASURED.md, or for the Try it page from docs/TRY-SWEEP.md, or for CPU cost from docs/THROUGHPUT.md (project rule:
public numbers come from those files)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NUMBER = re.compile(r"(?<![\w.#/-])\d+(?:\.\d+)?(?!\w)")
# Not measurements: rule and licence versions, the language version, the first-commit date and time.
NOT_MEASURED = re.compile(r"rules V1\.1, section 10|Python 3\.12|License 1\.1|\d\d:\d\d IST|\d{1,2} [A-Z][a-z]+ \d{4}")


def unmeasured(text: str, measured: str) -> list[str]:
    allowed = set(NUMBER.findall(measured))
    out = []
    for line in text.splitlines():
        if line.lstrip().startswith(("#", "http")):
            continue
        body = NOT_MEASURED.sub("", re.sub(r"^\s*\d+\.\s", "", line))
        out += [n for n in NUMBER.findall(body) if n not in allowed]
    return out


def measured_text() -> str:
    return "\n".join((ROOT / f).read_text(encoding="utf-8") for f in ("docs/MEASURED.md", "docs/TRY-SWEEP.md", "docs/THROUGHPUT.md"))


def test_hantar_numbers_are_in_measured():
    text = (ROOT / "docs/hantar/HANTAR.md").read_text(encoding="utf-8")
    assert unmeasured(text, measured_text()) == []


def test_readme_results_numbers_are_in_measured():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("\n## Measured results\n", 1)[1].split("\n## ", 1)[0]
    assert "| Duplicate records let through |" in section  # the results table is inside the checked section
    assert unmeasured(section, measured_text()) == []


def test_detector_flags_an_unmeasured_number():
    assert unmeasured("It withdrew 899 alerts, 443 after final.", "1391 and 2433") == ["899", "443"]
    assert unmeasured("1. Step one with 1391 alerts.", "1391") == []
