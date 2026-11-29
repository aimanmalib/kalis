"""Live and offline sections of MEASURED.md never overwrite each other; the live table shows what the dashboard scored."""

import sys
from datetime import datetime, timezone
from pathlib import Path

from kalis import measure

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import live_record  # noqa: E402

OFFLINE = "# Measured results\n\nOffline table.\n\n## Live run over the Condense sandbox Kafka cluster\n\nNot run yet.\n"


def test_splice_replaces_only_the_live_section():
    out = measure.splice_live(OFFLINE, "## Live run over X\n\nNew.\n")
    assert out.startswith("# Measured results\n\nOffline table.\n\n## Live run over X\n\nNew.")
    assert "Not run yet" not in out
    assert measure.splice_live(OFFLINE, None) == OFFLINE
    assert measure.live_section(OFFLINE).startswith(measure.LIVE_HEADING)
    # the offline tool keeps a recorded live section when it regenerates the file
    regenerated = measure.splice_live("# Measured results\n\nRerun.\n\n## Live run stub\n", measure.live_section(out))
    assert regenerated.endswith("New.\n") and "Rerun." in regenerated


def test_render_reports_counts_elapsed_and_both_pipelines():
    state = {"counts": {"naive": 10, "kalis": 9, "truth": 30},
             "metrics": {"naive": {"ref_events": 7, "fp": 2, "fn": 3, "dup_leaked": 59, "median_err_s": 0.82},
                         "kalis": {"ref_events": 7, "fp": 0, "fn": 5, "dup_leaked": 0, "median_err_s": 0.0}}}
    rec = datetime(2026, 11, 28, 13, 18, tzinfo=timezone.utc)
    text = live_record.render(state, "202611281248", 1, rec, 120, 120, "host")
    assert text.startswith(measure.LIVE_HEADING)
    assert "30 of the scenario's 120 minutes" in text
    assert "naive 10, Kalis 9, truth 30" in text
    assert "| Duplicate records let through | 59 | 0 |" in text
    assert "| Final geofence events | n/a | n/a |" in text
    full = live_record.render(state, "202611281248", 1, datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc), 120, 120, "host")
    assert "the full scenario" in full
    assert "not inside a Condense Application" in full


def test_condense_run_is_a_rolling_window_snapshot():
    """Blocks in Condense (ADR 0025): the endless run is reported as the dashboard's rolling window, with awaiting apart."""
    state = {"counts": {"naive": 10, "kalis": 9, "truth": 30},
             "metrics": {"window_min": 60, "horizon_s": 660,
                         "naive": {"fp": 153, "fn": 18, "awaiting": 1, "exit_in_silence": 11},
                         "kalis": {"fp": 4, "fn": 0, "awaiting": 2, "exit_in_silence": 2}}}
    rec = datetime(2026, 11, 29, 2, 44, tzinfo=timezone.utc)
    text = live_record.render(state, "202611290044", 1, rec, 120, 120, "condense")
    assert "120 minutes after the start" in text and "full scenario" not in text
    assert "applications in the team's Condense workspace" in text and "deploy/live.sh" not in text
    assert "rolling window of the last 60 minutes" in text and "younger than 660 s" in text
    assert "| Awaiting confirmation | 1 | 2 |" in text
    assert "| False exits while a truck was silent | 11 | 2 |" in text
    assert "Median" not in text
