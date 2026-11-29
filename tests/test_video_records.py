"""The records shown in the video come from the generator and inject code, not from hand-typed text."""
import json
import pathlib

from tools.video_records import LATE_MS, pick

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_rows_are_a_duplicate_and_a_late_record():
    a, b, late = pick(1)["rows"]
    assert (a["device"], a["seq"], a["event"]) == (b["device"], b["seq"], b["event"])
    assert a["arrived"] != b["arrived"]
    assert late["late_s"] * 1000 > LATE_MS


def test_video_text_matches_the_code():
    teks = json.loads((ROOT / "video" / "filem.json").read_text())["teks"]
    rows = pick(1)["rows"]
    for n, r in enumerate(rows, 1):
        assert [teks[f"rec_{n}{k}"] for k in "dsea"] == [r["device"], str(r["seq"]), r["event"], r["arrived"]]
    assert teks["rec_3t"].startswith(f"{rows[2]['late_s'] // 60} minutes")
