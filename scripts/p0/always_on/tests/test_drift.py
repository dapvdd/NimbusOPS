"""Tests for scripts/p0/always_on/drift.py — Task 4 (TDD)."""
import sys
from datetime import timedelta
from pathlib import Path
from subprocess import CompletedProcess

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

from scripts.p0.always_on.common import utc_now
from scripts.p0.always_on.drift import (
    DriftBlocked,
    DriftState,
    assert_can_issue,
    check_drift,
)


@pytest.fixture
def runner_stub():
    return lambda argv, timeout=30: CompletedProcess(argv, 0, "", "")


def test_unsynchronized_blocks(runner_stub):
    state = check_drift(runner=runner_stub, status="UNSYNCHRONIZED", stripchart_text="")
    assert state.status == "BLOCKED" and state.threshold_s == 60


def test_offset_over_60_blocks(runner_stub):
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="+00:01:30.000s")
    assert state.status == "BLOCKED" and state.offset_s > 60


def test_backwards_jump_blocks(runner_stub):
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="-00:00:03.000s")
    assert state.status == "BLOCKED"


def test_guest_time_disagreement_blocks(runner_stub):
    state = check_drift(
        runner=runner_stub,
        status="SYNCHRONIZED",
        stripchart_text="+00.100s",
        guest_now=utc_now() - timedelta(minutes=5),
    )
    assert state.status == "BLOCKED"


def test_assert_can_issue_raises():
    with pytest.raises(DriftBlocked):
        assert_can_issue(DriftState("BLOCKED", 0.0, "w32tm", 60, "issue"), "issue")


def test_ok_state_allows_issue(runner_stub):
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="+00.100s")
    assert state.status == "OK"
    assert_can_issue(state, "issue")  # must not raise


def test_warn_state_at_6s(runner_stub):
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="+00:00:06.000s")
    assert state.status == "WARN"


def test_short_form_parsed_correctly(runner_stub):
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="+00.050s")
    assert abs(state.offset_s - 0.05) < 1e-9


def test_long_form_parsed_correctly(runner_stub):
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="+00:00:30.000s")
    assert abs(state.offset_s - 30.0) < 1e-9


def test_driftstate_is_frozen():
    ds = DriftState("OK", 0.1, "w32tm", 60, "")
    with pytest.raises((AttributeError, TypeError)):
        ds.status = "BLOCKED"  # type: ignore[misc]


def test_assert_can_issue_ok_does_not_raise():
    assert_can_issue(DriftState("OK", 0.1, "w32tm", 60, ""), "issue")


def test_assert_can_issue_warn_does_not_raise():
    assert_can_issue(DriftState("WARN", 6.0, "w32tm", 60, ""), "issue")


def test_w32time_status_local_cmos_unsynchronized(tmp_path, monkeypatch):
    """w32time_status returns UNSYNCHRONIZED when Source is Local CMOS Clock."""
    from scripts.p0.always_on.drift import w32time_status

    cmos_output = (
        "Leap Indicator: 0(no warning)\r\n"
        "Stratum: 3 (secondary reference - syncd by (S)NTP)\r\n"
        "Precision: -23 (119.209ns per tick)\r\n"
        "Root Delay: 0.0312500s\r\n"
        "Root Dispersion: 7.8125000s\r\n"
        "ReferenceId: 0xC0A80101 (source IP:  192.168.1.1)\r\n"
        "Last Successful Sync Time: 11/28/2026 12:00:00 PM\r\n"
        "Source: Local CMOS Clock\r\n"
        "Poll Interval: 10 (1024s)\r\n"
    )
    runner = lambda argv, timeout=30: CompletedProcess(argv, 0, cmos_output, "")
    assert w32time_status(runner=runner) == "UNSYNCHRONIZED"


def test_w32time_status_nonzero_exit_unsynchronized():
    from scripts.p0.always_on.drift import w32time_status

    runner = lambda argv, timeout=30: CompletedProcess(argv, 1, "", "error")
    assert w32time_status(runner=runner) == "UNSYNCHRONIZED"


def test_w32time_status_no_stratum_unsynchronized():
    from scripts.p0.always_on.drift import w32time_status

    runner = lambda argv, timeout=30: CompletedProcess(argv, 0, "Source: time.windows.com\r\n", "")
    assert w32time_status(runner=runner) == "UNSYNCHRONIZED"


def test_w32time_status_synchronized():
    from scripts.p0.always_on.drift import w32time_status

    good_output = (
        "Stratum: 3 (secondary reference - syncd by (S)NTP)\r\n"
        "Source: time.windows.com\r\n"
    )
    runner = lambda argv, timeout=30: CompletedProcess(argv, 0, good_output, "")
    assert w32time_status(runner=runner) == "SYNCHRONIZED"


def test_stripchart_last_sample_used(runner_stub):
    """Only the last line matching the offset pattern is used."""
    text = "+00:00:01.000s\n+00:01:30.000s"
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text=text)
    assert state.status == "BLOCKED" and state.offset_s > 60


def test_no_bypass_on_parse_failure(runner_stub):
    """Unparseable stripchart with SYNCHRONIZED status must still block (fail closed)."""
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="garbage")
    assert state.status == "BLOCKED"


def test_stripchart_timestamp_prefix_parsed(runner_stub):
    """Real w32tm output prefixes each sample with a timestamp; parse the offset."""
    text = "Tracking pool.ntp.org [103.169.192.229:123].\n11:39:24, +00.0015550s\n"
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text=text)
    assert state.status == "OK" and abs(state.offset_s - 0.001555) < 1e-6


def test_state_persisted(runner_stub, tmp_path, monkeypatch):
    """check_drift persists drift-state.json via atomic_write_json."""
    import json
    import scripts.p0.always_on.drift as drift_mod

    written = {}

    def fake_atomic_write(path, payload):
        written["path"] = path
        written["payload"] = payload

    monkeypatch.setattr(drift_mod, "atomic_write_json", fake_atomic_write)
    monkeypatch.setattr(drift_mod, "state_path", lambda name: tmp_path / name)

    check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="+00.100s")

    assert "path" in written
    p = written["payload"]
    assert "offset_s" in p
    assert "threshold_s" in p
    assert "source" in p
    assert "blocked_operation" in p
    assert "utc_timestamp" in p
