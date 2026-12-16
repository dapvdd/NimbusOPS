"""F4: Add Server approval plan TTL is configurable, sane, and exposed.

The plan expiry was hardcoded at 300_000 ms (5 minutes) — too short for a
self-service operator to review facts and confirm. The TTL now defaults to
1_800_000 ms (30 minutes), is configurable via NIMBUSOPS_APPROVAL_TTL_MS, and
out-of-range or unparseable values fall back to the default with a warning
(startup must never crash on a bad env value). The approval hash/dedup
mechanism is untouched.
"""

import json
import logging
from types import SimpleNamespace

import pytest

from backend.app.api import provisioning as provisioning_api
from backend.app.main import app
from backend.app.models import Operator
from backend.app.provisioning.ssh import Target
from backend.app.services.provisioning import (
    approval_ttl_ms,
    save_plan,
)


@pytest.fixture()
def registration(client, monkeypatch, tmp_path):
    profiles = tmp_path / "profiles.json"
    profiles.write_text(json.dumps({"ubuntu": {
        "identity_file": "/operator/ubuntu.key",
        "known_hosts": "/operator/known_hosts",
    }}))
    targets = tmp_path / "targets.json"
    monkeypatch.setenv("NIMBUSOPS_SSH_PROFILES_FILE", str(profiles))
    monkeypatch.setenv("NIMBUSOPS_SSH_TARGETS_FILE", str(targets))
    app.dependency_overrides[provisioning_api.admin] = lambda: SimpleNamespace(id="admin")
    yield client, targets
    app.dependency_overrides.clear()


@pytest.fixture()
def actor(db_session):
    op = Operator(username="ttl-admin", password_hash="SI_SECRET_PASSWORD_QQ7TT4LM", role="ADMIN")
    db_session.add(op)
    db_session.commit()
    return op


@pytest.fixture()
def target():
    return Target(
        "ttl-target", "192.0.2.10", "installer", "ttl-vm", "/run/key", "/etc/known", "b" * 32
    )


def _plan_expires_in(db_session, actor, target) -> int:
    plan = save_plan(db_session, actor.id, target, {"hostname": target.hostname})
    return plan.expires_at - plan.created_at


# ------------------------------------------------------------ TTL resolution


def test_ttl_defaults_to_30_minutes(monkeypatch):
    """No env value: the documented default is 1_800_000 ms (30 min)."""
    monkeypatch.delenv("NIMBUSOPS_APPROVAL_TTL_MS", raising=False)
    assert approval_ttl_ms() == 1_800_000


@pytest.mark.parametrize("value,expected", [
    ("60000", 60_000),          # minimum boundary is inclusive
    ("3600000", 3_600_000),     # maximum boundary is inclusive
    ("900000", 900_000),
])
def test_ttl_env_value_within_range(monkeypatch, value, expected):
    monkeypatch.setenv("NIMBUSOPS_APPROVAL_TTL_MS", value)
    assert approval_ttl_ms() == expected


@pytest.mark.parametrize("value", [
    "59999",     # just under the minimum
    "3600001",   # just over the maximum
    "0",
    "-60000",
    "not-a-number",
    "",
])
def test_ttl_out_of_range_or_invalid_falls_back_with_warning(monkeypatch, value):
    monkeypatch.setenv("NIMBUSOPS_APPROVAL_TTL_MS", value)
    with _capture_logs("nimbusops.provisioning") as logs:
        assert approval_ttl_ms() == 1_800_000
    assert any("NIMBUSOPS_APPROVAL_TTL_MS" in message for message in logs), logs


class _capture_logs(list):
    """Context manager: collect formatted log records emitted under a logger."""

    def __init__(self, logger_name):
        super().__init__()
        self._logger = logging.getLogger(logger_name)

    def __enter__(self):
        class _Handler(logging.Handler):
            def emit(inner, record):
                self.append(record.getMessage())

        self._handler = _Handler()
        self._logger.addHandler(self._handler)
        return self

    def __exit__(self, *exc):
        self._logger.removeHandler(self._handler)
        return False


# ------------------------------------------------------- plan uses active TTL


def test_save_plan_uses_default_ttl(db_session, actor, target, monkeypatch):
    monkeypatch.delenv("NIMBUSOPS_APPROVAL_TTL_MS", raising=False)
    assert _plan_expires_in(db_session, actor, target) == 1_800_000


def test_save_plan_uses_configured_ttl(db_session, actor, target, monkeypatch):
    monkeypatch.setenv("NIMBUSOPS_APPROVAL_TTL_MS", "600000")
    assert _plan_expires_in(db_session, actor, target) == 600_000


def test_save_plan_falls_back_when_env_invalid(db_session, actor, target, monkeypatch):
    monkeypatch.setenv("NIMBUSOPS_APPROVAL_TTL_MS", "1")  # below minimum
    assert _plan_expires_in(db_session, actor, target) == 1_800_000


# --------------------------------------------------- setup-contract exposure


def test_setup_contract_exposes_active_ttl(registration, monkeypatch):
    """GET /provisioning/setup-contract reports the TTL an operator can rely on."""
    client, _ = registration
    monkeypatch.setenv("NIMBUSOPS_APPROVAL_TTL_MS", "900000")
    response = client.get("/api/v1/provisioning/setup-contract")
    assert response.status_code == 200
    data = response.json()
    assert data["approval_ttl_ms"] == 900_000


def test_setup_contract_exposes_default_ttl(registration, monkeypatch):
    client, _ = registration
    monkeypatch.delenv("NIMBUSOPS_APPROVAL_TTL_MS", raising=False)
    response = client.get("/api/v1/provisioning/setup-contract")
    assert response.status_code == 200
    assert response.json()["approval_ttl_ms"] == 1_800_000
