"""Tests for scripts/p0/always_on/cert_lifecycle.py -- Task 5."""
import json
import shutil
from types import SimpleNamespace

import pytest

from scripts.p0.always_on import cert_lifecycle, pki
from scripts.p0.always_on.cert_lifecycle import activate, inspect, renew, rollback
from scripts.p0.always_on.drift import DriftBlocked, DriftState


@pytest.fixture
def pki_case(tmp_path, monkeypatch):
    monkeypatch.setattr(cert_lifecycle, "ROOT", tmp_path)
    monkeypatch.setattr(cert_lifecycle, "state_path", lambda name: tmp_path / name)
    monkeypatch.setattr(cert_lifecycle, "atomic_write_json", lambda *a, **k: None)
    events = []
    state_log = tmp_path / "cert-events.jsonl"
    ok_state = DriftState("OK", 0.1, "w32tm", 60, "")
    root_dir = tmp_path / "root"
    issuing = tmp_path / "issuing"
    pki.ceremony(root_dir, issuing)
    bundle = tmp_path / "pki" / "bundles" / "current.pem"
    pki.build_bundle(root_dir / "root.pem", issuing / "issuing.pem", bundle)
    issued = tmp_path / "pki" / "issued" / "server"
    pki.issue_server(issuing, issued)
    shutil.copy2(bundle, issued / "bundle.pem")

    candidate = tmp_path / "candidate"
    candidate.mkdir()
    pki.issue_server(issuing, candidate)
    shutil.copy2(bundle, candidate / "bundle.pem")

    return SimpleNamespace(
        tmp=tmp_path,
        events=events,
        state_log=state_log,
        candidate=candidate,
        previous=tmp_path / "pki" / "previous",
        issuing=issuing,
        bundle=bundle,
        issued=issued,
        ok_state=ok_state,
        reload_fn=lambda: events.append("reload"),
    )


def _events(state_log):
    if not state_log.exists():
        return []
    return [json.loads(line) for line in state_log.read_text().splitlines() if line.strip()]


def _actions(state_log):
    return [event["action"] for event in _events(state_log)]


def test_renew_when_30_days(pki_case, monkeypatch):
    monkeypatch.setattr(cert_lifecycle, "days_remaining", lambda *_: 29)
    result = renew(pki_case.issuing, pki_case.ok_state,
                   reload_fn=pki_case.reload_fn, verify_fn=lambda: True)
    assert result["action"] == "RENEW" and pki_case.events == ["reload"]
    assert _actions(pki_case.state_log)[-1] == "RENEW"


def test_renew_uses_server_leaf_expiry(pki_case, monkeypatch):
    def days(path, *_a, **_k):
        return 29 if str(path).endswith("server.pem") else 400
    monkeypatch.setattr(cert_lifecycle, "days_remaining", days)
    result = renew(pki_case.issuing, pki_case.ok_state,
                   reload_fn=pki_case.reload_fn, verify_fn=lambda: True)
    assert result["action"] == "RENEW" and pki_case.events == ["reload"]


def test_renew_noop_when_server_fresh_even_if_issuing_due(pki_case, monkeypatch):
    def days(path, *_a, **_k):
        return 45 if str(path).endswith("server.pem") else 5
    monkeypatch.setattr(cert_lifecycle, "days_remaining", days)
    result = renew(pki_case.issuing, pki_case.ok_state,
                   reload_fn=pki_case.reload_fn, verify_fn=lambda: True)
    assert result["action"] == "NOOP" and pki_case.events == []


def test_renew_noop_when_above_threshold(pki_case, monkeypatch):
    monkeypatch.setattr(cert_lifecycle, "days_remaining", lambda *_: 45)
    result = renew(pki_case.issuing, pki_case.ok_state,
                   reload_fn=pki_case.reload_fn, verify_fn=lambda: True)
    assert result["action"] == "NOOP" and pki_case.events == []


def test_renew_initial_enrollment_without_server_cert(pki_case, monkeypatch):
    monkeypatch.setattr(cert_lifecycle, "days_remaining", lambda *_a, **_k: 400)
    shutil.rmtree(pki_case.issued)
    result = renew(pki_case.issuing, pki_case.ok_state,
                   reload_fn=pki_case.reload_fn, verify_fn=lambda: True)
    assert result["action"] == "RENEW" and pki_case.events == ["reload"]


def test_renew_blocked_by_drift(pki_case):
    blocked = DriftState("BLOCKED", 90, "w32tm", 60, "issue")
    with pytest.raises(DriftBlocked):
        renew(pki_case.issuing, blocked,
              reload_fn=lambda: pytest.fail("reload must not run"), verify_fn=lambda: True)
    assert pki_case.events == []


def test_rollback_on_failed_verification(pki_case):
    result = activate(pki_case.candidate, pki_case.ok_state,
                      reload_fn=pki_case.reload_fn, verify_fn=lambda: False)
    assert result["action"] == "ROLLBACK" and pki_case.events == ["reload", "reload"]
    assert result["rollback_result"] == "ALERT"
    event = _events(pki_case.state_log)[-1]
    assert event["action"] == "ROLLBACK"
    assert event["before"] and event["after"]


def test_drift_block_prevents_activation(pki_case):
    with pytest.raises(DriftBlocked):
        activate(pki_case.candidate, DriftState("BLOCKED", 90, "w32tm", 60, "issue"),
                 reload_fn=lambda: pytest.fail("reload must not run"), verify_fn=lambda: True)


def test_events_contain_no_key_material(pki_case):
    activate(pki_case.candidate, pki_case.ok_state,
             reload_fn=pki_case.reload_fn, verify_fn=lambda: True)
    text = pki_case.state_log.read_text()
    assert text and "PRIVATE KEY" not in text


def test_missing_candidate_material_fails_closed(pki_case):
    empty = pki_case.tmp / "empty"
    empty.mkdir()
    with pytest.raises(FileNotFoundError, match="incomplete candidate"):
        activate(empty, pki_case.ok_state,
                 reload_fn=lambda: pytest.fail("reload must not run"), verify_fn=lambda: True)
    assert pki_case.events == []


def test_rollback_preserves_previous_and_restores_file(pki_case):
    before = (pki_case.issued / "server.pem").read_bytes()
    result = activate(pki_case.candidate, pki_case.ok_state,
                      reload_fn=pki_case.reload_fn, verify_fn=lambda: False)
    assert result["action"] == "ROLLBACK"
    assert (pki_case.issued / "server.pem").read_bytes() == before
    assert (pki_case.previous / "server.pem").is_file()


@pytest.mark.parametrize(
    "days,expected_action,expected_alert",
    [
        (45, "OK", None),
        (30, "RENEW", None),
        (14, "RENEW", "ALERT_14"),
        (5, "RENEW", "ALERT_7"),
    ],
)
def test_inspect_thresholds(pki_case, monkeypatch, days, expected_action, expected_alert):
    monkeypatch.setattr(cert_lifecycle, "days_remaining", lambda *_a, **_k: days)
    issuing = pki_case.tmp / "pki" / "issuing" / "issuing.pem"
    issuing.parent.mkdir(parents=True, exist_ok=True)
    issuing.write_text("dummy")
    report = inspect()
    assert report["action"] == expected_action
    # Both issuing and server certs are inspected; each may emit one alert.
    assert _actions(pki_case.state_log) == ([expected_alert] * 2 if expected_alert else [])
