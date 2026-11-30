"""Fail-closed clock drift gate with W32Time semantics.

Consumes: run, atomic_write_json, state_path, utc_now from common.
Produces: DriftState, DriftBlocked, w32time_status, check_drift, assert_can_issue.

W32Time peers queried for status: time.windows.com (primary), pool.ntp.org (fallback).
This module only *reads* W32Time status — it never configures the service.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from subprocess import CompletedProcess
from typing import Callable

from scripts.p0.always_on.common import atomic_write_json, state_path, utc_now

log = logging.getLogger(__name__)

# Thresholds (seconds).
_WARN_S = 5.0
_BLOCK_S = 60.0

# W32Time stripchart offset patterns.
# Short form: +00.100s  (seconds only)
_RE_SHORT = re.compile(r"^([+-])(\d+)\.(\d+)s$")
# Long form: +00:01:30.000s  (HH:MM:SS.mmm)
_RE_LONG = re.compile(r"^([+-])(\d+):(\d+):(\d+)\.(\d+)s$")


@dataclass(frozen=True)
class DriftState:
    status: str           # "OK" | "WARN" | "BLOCKED"
    offset_s: float
    source: str
    threshold_s: float
    blocked_operation: str


class DriftBlocked(RuntimeError):
    """Raised by assert_can_issue when drift gate is BLOCKED."""


# ---------------------------------------------------------------------------
# W32Time status query
# ---------------------------------------------------------------------------

def w32time_status(runner: Callable[..., CompletedProcess] | None = None) -> str:
    """Query W32Time and return 'SYNCHRONIZED' or 'UNSYNCHRONIZED'.

    Parses 'w32tm /query /status'. Nonzero exit, 'Source: Local CMOS Clock',
    or absent Stratum line → UNSYNCHRONIZED.
    """
    if runner is None:
        from scripts.p0.always_on.common import run
        runner = run

    result = runner(["w32tm", "/query", "/status"], timeout=15)
    if result.returncode != 0:
        log.warning("w32tm /query /status exited %d", result.returncode)
        return "UNSYNCHRONIZED"

    stdout = result.stdout or ""
    if "Source: Local CMOS Clock" in stdout:
        log.warning("W32Time source is Local CMOS Clock — not NTP-synced")
        return "UNSYNCHRONIZED"
    if not re.search(r"(?m)^Stratum:\s+\d+", stdout):
        log.warning("W32Time output missing Stratum line")
        return "UNSYNCHRONIZED"

    return "SYNCHRONIZED"


# ---------------------------------------------------------------------------
# Stripchart parser
# ---------------------------------------------------------------------------

def _parse_offset(text: str) -> float | None:
    """Return signed offset in seconds from the last w32tm stripchart sample.

    Accepts '+00.100s' (short) and '+00:01:30.000s' (long) forms.
    Returns None when no matching sample is found.
    """
    offset: float | None = None
    for line in text.splitlines():
        line = line.strip()
        # Real `w32tm /stripchart` prefixes samples with "HH:MM:SS, ".
        line = line.rsplit(",", 1)[-1].strip() if "," in line else line
        m = _RE_SHORT.match(line)
        if m:
            sign, sec, frac = m.groups()
            val = float(f"{sec}.{frac}")
            offset = val if sign == "+" else -val
            continue
        m = _RE_LONG.match(line)
        if m:
            sign, hh, mm, ss, frac = m.groups()
            val = int(hh) * 3600 + int(mm) * 60 + int(ss) + float(f"0.{frac}")
            offset = val if sign == "+" else -val
    return offset


# ---------------------------------------------------------------------------
# Main gate
# ---------------------------------------------------------------------------

def check_drift(
    runner: Callable[..., CompletedProcess] | None = None,
    status: str | None = None,
    stripchart_text: str | None = None,
    guest_now: datetime | None = None,
    now: datetime | None = None,
) -> DriftState:
    """Evaluate clock drift and return a DriftState.

    Parameters
    ----------
    runner:
        Subprocess runner (injected in tests).
    status:
        Pre-computed W32Time status string; if None, w32time_status() is called.
    stripchart_text:
        Pre-fetched stripchart output; if None, w32tm /stripchart is called.
    guest_now:
        Guest VM's reported UTC time for controller/guest disagreement check.
    now:
        Controller's current UTC time (defaults to utc_now()).

    Returns a DriftState with status 'OK', 'WARN', or 'BLOCKED'.
    Persists drift-state.json via atomic_write_json.
    Fail-closed: any parse failure → BLOCKED.
    """
    if runner is None:
        from scripts.p0.always_on.common import run
        runner = run

    controller_now = now or utc_now()

    # --- Step 1: W32Time sync status ---
    if status is None:
        status = w32time_status(runner=runner)

    if status == "UNSYNCHRONIZED":
        return _make_state("BLOCKED", 0.0, "w32tm", _BLOCK_S, "", controller_now)

    # --- Step 2: Stripchart offset ---
    if stripchart_text is None:
        result = runner(
            ["w32tm", "/stripchart", "/computer:time.windows.com", "/samples:5", "/dataonly"],
            timeout=30,
        )
        if result.returncode != 0:
            log.warning("w32tm /stripchart nonzero exit %d", result.returncode)
            return _make_state("BLOCKED", 0.0, "w32tm", _BLOCK_S, "stripchart_failed", controller_now)
        stripchart_text = result.stdout or ""

    offset_s = _parse_offset(stripchart_text)

    if offset_s is None:
        log.warning("Could not parse stripchart output — failing closed")
        return _make_state("BLOCKED", 0.0, "w32tm", _BLOCK_S, "parse_failed", controller_now)

    # Negative (backwards) jump — always block.
    if offset_s < 0:
        log.warning("Negative clock offset %.3fs — backwards jump blocked", offset_s)
        return _make_state("BLOCKED", offset_s, "w32tm", _BLOCK_S, "backwards_jump", controller_now)

    # Offset threshold.
    if offset_s > _BLOCK_S:
        log.warning("Clock offset %.3fs exceeds block threshold %.0fs", offset_s, _BLOCK_S)
        return _make_state("BLOCKED", offset_s, "w32tm", _BLOCK_S, "offset_exceeded", controller_now)

    # --- Step 3: Guest/controller disagreement ---
    if guest_now is not None:
        # Ensure both are timezone-aware for comparison.
        g = guest_now if guest_now.tzinfo else guest_now.replace(tzinfo=timezone.utc)
        disagreement = abs((controller_now - g).total_seconds())
        if disagreement > _BLOCK_S:
            log.warning("Guest/controller disagreement %.1fs exceeds %.0fs", disagreement, _BLOCK_S)
            return _make_state("BLOCKED", disagreement, "w32tm", _BLOCK_S, "guest_disagreement", controller_now)

    # --- Warn band ---
    if offset_s > _WARN_S:
        log.warning("Clock offset %.3fs exceeds warn threshold %.0fs", offset_s, _WARN_S)
        return _make_state("WARN", offset_s, "w32tm", _BLOCK_S, "", controller_now)

    return _make_state("OK", offset_s, "w32tm", _BLOCK_S, "", controller_now)


def _make_state(
    status: str,
    offset_s: float,
    source: str,
    threshold_s: float,
    blocked_operation: str,
    now: datetime,
) -> DriftState:
    state = DriftState(
        status=status,
        offset_s=offset_s,
        source=source,
        threshold_s=threshold_s,
        blocked_operation=blocked_operation,
    )
    _persist(state, now)
    return state


def _persist(state: DriftState, now: datetime) -> None:
    path = state_path("drift-state.json")
    atomic_write_json(
        path,
        {
            "status": state.status,
            "offset_s": state.offset_s,
            "source": state.source,
            "threshold_s": state.threshold_s,
            "blocked_operation": state.blocked_operation,
            "utc_timestamp": now.isoformat(),
        },
    )


# ---------------------------------------------------------------------------
# Gate assertion
# ---------------------------------------------------------------------------

def assert_can_issue(state: DriftState, operation: str) -> None:
    """Raise DriftBlocked if the drift gate is BLOCKED.

    Never bypass. No silent default to OK.
    """
    if state.status == "BLOCKED":
        raise DriftBlocked(
            f"Clock drift gate BLOCKED for operation '{operation}': "
            f"offset={state.offset_s:.3f}s threshold={state.threshold_s:.0f}s "
            f"source={state.source} reason={state.blocked_operation!r}"
        )
