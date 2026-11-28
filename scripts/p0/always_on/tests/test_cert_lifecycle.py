"""Tests for scripts/p0/always_on/cert_lifecycle.py — Task 5 (TDD)."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.p0.always_on import cert_lifecycle
from scripts.p0.always_on.cert_lifecycle import activate, renew
from scripts.p0.always_on.drift import DriftBlocked, DriftState


@pytest.fixture
def pki_case(tmp_path, monkeypatch):
    monkeypatch.setattr(cert_lifecycle, "state_path", lambda name: tmp_path / name)
    monkeypatch.setattr(cert_lifecycle, "atomic_write_json", lambda *a, **k: None)
    events = []
    state_log = tmp_path / "cert-events.jsonl"
    ok_state = DriftState("OK", 0.1, "w32tm", 60, "")
    return SimpleNamespace(
        tmp=tmp_path,
        events=events,
        state_log=state_log,
        candidate=tmp_path / "candidate",
        previous=tmp_path / "previous",
        issuing=tmp_path / "issuing",
        ok_state=ok_state,
        reload_fn=lambda: events.append("reload"),
    )


def test_renew_when_30_days(pki_case, monkeypatch):
    monkeypatch.setattr(cert_lifecycle, "days_remaining", lambda *_: 29)
    result = renew(pki_case.issuing, pki_case.ok_state,
                   reload_fn=pki_case.reload_fn, verify_fn=lambda: True)
    assert result["action"] == "RENEW" and pki_case.events == ["reload"]


def test_rollback_on_failed_verification(pki_case):
    result = activate(pki_case.candidate, pki_case.ok_state,
                      reload_fn=pki_case.reload_fn, verify_fn=lambda: False)
    assert result["action"] == "ROLLBACK" and pki_case.events == ["reload", "reload"]
    assert json.loads(pki_case.state_log.read_text().splitlines()[-1])["action"] == "ROLLBACK"


def test_drift_block_prevents_activation(pki_case):
    with pytest.raises(DriftBlocked):
        activate(pki_case.candidate, DriftState("BLOCKED", 90, "w32tm", 60, "issue"),
                 reload_fn=lambda: pytest.fail("reload must not run"), verify_fn=lambda: True)


def test_events_contain_no_key_material(pki_case):
    activate(pki_case.candidate, pki_case.ok_state,
             reload_fn=pki_case.reload_fn, verify_fn=lambda: True)
    text = pki_case.state_log.read_text()
    assert text and "PRIVATE KEY" not in text
