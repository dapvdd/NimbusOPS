"""Certificate lifecycle: expiry inspection, staged activation, rollback.

No key bytes are logged. Every activation passes through the drift gate, real
chain verification stays on, and a failed post-reload probe restores the
previous certificate and reloads again.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import ssl
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Callable

from scripts.p0.always_on import pki
from scripts.p0.always_on.pki import days_remaining
from scripts.p0.always_on.common import (
    REPO,
    ROOT,
    append_event,
    atomic_write_json,
    run,
    state_path,
    utc_now,
)
from scripts.p0.always_on.drift import DriftState, assert_can_issue

RENEW_DAYS = 30
ALERT_DAYS_14 = 14
ALERT_DAYS_7 = 7
_SERVER_FILES = ("server.key", "server.pem", "bundle.pem")


def _issued_dir() -> Path:
    return ROOT / "pki" / "issued" / "server"


def _staging_dir() -> Path:
    return ROOT / "pki" / "staging" / "server"


def _previous_dir() -> Path:
    return ROOT / "pki" / "previous"


def _fingerprint(path: Path) -> str:
    """SHA-256 of a public certificate file; never reads a private key."""
    if not path.exists():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _event(action: str, result: str, before: str = "", after: str = "") -> None:
    record = {
        "utc": utc_now().isoformat(),
        "action": action,
        "result": result,
        "before": before,
        "after": after,
    }
    append_event(state_path("cert-events.jsonl"), record)
    atomic_write_json(state_path("cert-lifecycle-state.json"), record)


def _default_reload() -> None:
    """Ask the supervisor to restart the proxy (brief listener gap accepted)."""
    script = REPO / "scripts" / "p0" / "always_on" / "supervise.py"
    proc = run([sys.executable, str(script), "--restart", "proxy"], timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f"proxy reload failed: {proc.stderr.strip()}")


def _default_verify() -> bool:
    """TLS-verified guest-side health probe; no verification bypass."""
    bundle = ROOT / "pki" / "bundles" / "current.pem"
    ctx = ssl.create_default_context(cafile=str(bundle))
    with urllib.request.urlopen(
        "https://127.0.0.1:28443/api/v1/health", context=ctx, timeout=10
    ) as response:
        return response.status == 200


def inspect(now: datetime | None = None) -> dict:
    """Read-only expiry inspection with threshold alerts in the event log."""
    issuing = ROOT / "pki" / "issuing" / "issuing.pem"
    server = _issued_dir() / "server.pem"
    report: dict = {
        "issuing_cert": str(issuing),
        "server_cert": str(server),
        "issuing_days": None,
        "server_days": None,
        "action": "OK",
    }
    for name, path in (("issuing", issuing), ("server", server)):
        days = days_remaining(path, now=now) if path.exists() else None
        report[f"{name}_days"] = days
        if days is None:
            continue
        if days <= RENEW_DAYS:
            report["action"] = "RENEW"
        if days <= ALERT_DAYS_7:
            _event("ALERT_7", f"{name}_days={days}")
        elif days <= ALERT_DAYS_14:
            _event("ALERT_14", f"{name}_days={days}")
    return report


def _stage_and_swap(candidate_dir: Path, issued: Path, previous: Path) -> None:
    """Copy candidate files to staging, keep previous, then replace atomically."""
    files = [name for name in _SERVER_FILES if (candidate_dir / name).exists()]
    stage = _staging_dir()
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True, exist_ok=True)
    for name in files:
        shutil.copy2(candidate_dir / name, stage / name)
    issued.mkdir(parents=True, exist_ok=True)
    previous.mkdir(parents=True, exist_ok=True)
    for name in files:
        if (issued / name).exists():
            shutil.copy2(issued / name, previous / name)
    for name in files:
        os.replace(stage / name, issued / name)


def rollback(
    previous_dir: Path,
    reload_fn: Callable[[], None] | None = None,
    verify_fn: Callable[[], bool] | None = None,
) -> dict:
    """Restore previous material, reload, probe, and record ROLLBACK."""
    reload_fn = reload_fn or _default_reload
    verify_fn = verify_fn or _default_verify
    issued = _issued_dir()
    before = _fingerprint(issued / "server.pem")

    files = [name for name in _SERVER_FILES if (Path(previous_dir) / name).exists()]
    stage = _staging_dir() / "rollback"
    shutil.rmtree(stage, ignore_errors=True)
    if files:
        stage.mkdir(parents=True, exist_ok=True)
        for name in files:
            shutil.copy2(Path(previous_dir) / name, stage / name)
        issued.mkdir(parents=True, exist_ok=True)
        for name in files:
            os.replace(stage / name, issued / name)
    else:
        # No prior material: remove the failed candidate rather than leave it live.
        for name in _SERVER_FILES:
            path = issued / name
            if path.exists():
                path.unlink()

    reload_fn()
    try:
        ok = bool(verify_fn())
    except Exception:
        ok = False
    result = "OK" if ok else "ALERT"
    after = _fingerprint(issued / "server.pem")
    _event("ROLLBACK", result, before, after)
    return {"action": "ROLLBACK", "result": result, "before": before, "after": after}


def _activate_impl(
    candidate_dir: Path,
    drift_state: DriftState,
    reload_fn: Callable[[], None] | None,
    verify_fn: Callable[[], bool] | None,
    action: str,
    gate_checked: bool = False,
) -> dict:
    """Shared activation path; emits exactly one action event."""
    if not gate_checked:
        assert_can_issue(drift_state, "issue")
    reload_fn = reload_fn or _default_reload
    verify_fn = verify_fn or _default_verify
    candidate = Path(candidate_dir)
    issued = _issued_dir()
    previous = _previous_dir()
    before = _fingerprint(issued / "server.pem")

    cert = candidate / "server.pem"
    key = candidate / "server.key"
    bundle = candidate / "bundle.pem"
    missing = [p.name for p in (cert, key, bundle) if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            f"incomplete candidate certificate material: {', '.join(missing)} in {candidate}"
        )

    verification = pki.verify_chain(
        cert, bundle, san_ip="127.0.0.1", key=key
    )
    if not verification.ok:
        _event("VERIFY_FAILED", "FAIL", before, before)
        raise RuntimeError(
            "candidate certificate failed verification: " + "; ".join(verification.reasons)
        )

    try:
        _stage_and_swap(candidate, issued, previous)
        reload_fn()
        if not verify_fn():
            raise RuntimeError("post-reload TLS verification failed")
    except Exception as exc:
        rb = rollback(previous, reload_fn=reload_fn, verify_fn=verify_fn)
        return {
            "action": "ROLLBACK",
            "result": f"{type(exc).__name__}: {exc}",
            "rollback_result": rb["result"],
        }

    after = _fingerprint(issued / "server.pem")
    _event(action, "OK", before, after)
    return {"action": action, "result": "OK", "before": before, "after": after}


def activate(
    candidate_dir: Path,
    drift_state: DriftState,
    reload_fn: Callable[[], None] | None = None,
    verify_fn: Callable[[], bool] | None = None,
) -> dict:
    """Verify, stage, activate, reload, probe; roll back on any failure."""
    return _activate_impl(candidate_dir, drift_state, reload_fn, verify_fn, "ACTIVATE")


def renew(
    issuing_dir: Path,
    drift_state: DriftState,
    reload_fn: Callable[[], None] | None = None,
    verify_fn: Callable[[], bool] | None = None,
) -> dict:
    """Issue a leaf when due, then activate it through the gate."""
    issuing = Path(issuing_dir)
    issuing_cert = issuing / "issuing.pem"
    if not (issuing / "issuing.key").is_file() or not issuing_cert.is_file():
        raise FileNotFoundError(
            f"issuing CA material incomplete in {issuing}"
        )

    assert_can_issue(drift_state, "issue")
    server_cert = _issued_dir() / "server.pem"
    if server_cert.is_file():
        days = days_remaining(server_cert)
        subject = "server certificate"
    else:
        days = RENEW_DAYS  # initial enrollment: no active leaf to preserve
        subject = "server certificate (absent)"
    if days > RENEW_DAYS:
        return {"action": "NOOP", "result": f"{subject} has {days} days remaining"}

    candidate = ROOT / "pki" / "staging" / "candidate"
    shutil.rmtree(candidate, ignore_errors=True)
    candidate.mkdir(parents=True, exist_ok=True)
    pki.issue_server(issuing, candidate)

    active_bundle = ROOT / "pki" / "bundles" / "current.pem"
    if not active_bundle.is_file():
        raise FileNotFoundError(f"active CA bundle missing: {active_bundle}")
    shutil.copy2(active_bundle, candidate / "bundle.pem")

    return _activate_impl(
        candidate, drift_state, reload_fn, verify_fn, "RENEW", gate_checked=True
    )
