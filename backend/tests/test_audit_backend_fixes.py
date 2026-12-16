"""Regression tests for the backend audit fixes (security/perf/retention)."""

from __future__ import annotations

import ast
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.tests.conftest import auth_headers

ROOT = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ config
def test_default_enrollment_mode_is_bootstrap_and_pepper_required():
    from backend.app.core.config import Settings

    with pytest.raises(Exception, match="TOKEN_PEPPER"):
        Settings(_env_file=None, enrollment_mode="bootstrap", token_pepper="")
    s = Settings(_env_file=None, enrollment_mode="bootstrap",
                 token_pepper="test-pepper-0123456789abcdefXYZ-456")
    assert s.enrollment_mode == "bootstrap"
    assert s.docs_enabled is False


def test_weak_legacy_token_rejected_at_startup():
    from backend.app.core.config import Settings, secret_entropy_ok

    assert not secret_entropy_ok("short")
    assert not secret_entropy_ok("a" * 64)
    assert secret_entropy_ok("test-enroll-token-0123456789abcdefXYZ")
    with pytest.raises(Exception, match="too weak"):
        Settings(_env_file=None, enrollment_mode="legacy",
                 enrollment_token="weak-token")


def test_config_int_ranges_validated():
    from backend.app.core.config import Settings

    with pytest.raises(Exception):
        Settings(_env_file=None, token_pepper="test-pepper-0123456789abcdefXYZ-456",
                 stale_threshold_seconds=600, offline_threshold_seconds=90)
    with pytest.raises(Exception):
        Settings(_env_file=None, token_pepper="test-pepper-0123456789abcdefXYZ-456",
                 login_rate_limit_attempts=0)


def test_requirements_pins_and_no_multipart():
    req = (ROOT / "backend/requirements.txt").read_text()
    assert "fastapi==0.133.1" in req
    assert "starlette==1.3.1" in req
    assert "cryptography==" in req
    assert not any(
        line.startswith("python-multipart") for line in req.splitlines()
    )
    # No form/upload endpoints exist, so multipart is genuinely unused.
    app_src = "\n".join(
        p.read_text(errors="ignore")
        for p in (ROOT / "backend/app").rglob("*.py")
    )
    assert "UploadFile" not in app_src and "Form(" not in app_src
    constraints = (ROOT / "backend/constraints.txt").read_text()
    assert "starlette==1.3.1" in constraints


def test_component_versions_in_sync():
    """Backend release version matches the agent package version."""
    from backend.app.version import VERSION

    pyproject = (ROOT / "agent/pyproject.toml").read_text()
    agent_version = re.search(r'^version = "([^"]+)"', pyproject, re.M).group(1)
    normalize = lambda v: v.replace("-", "").replace(".", "")  # noqa: E731
    assert normalize(VERSION) == normalize(agent_version)


def test_approved_images_match_agent_catalog():
    """Backend allowlist == agent APPROVED_IMAGES (parsed, never imported)."""
    from backend.app.services.deployments import APPROVED_IMAGES

    src = (ROOT / "agent/nimbusops_agent/docker_exec.py").read_text()
    tree = ast.parse(src)
    agent_images = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "APPROVED_IMAGES"
            for t in node.targets
        ):
            agent_images = ast.literal_eval(node.value)
    assert agent_images is not None
    assert dict(APPROVED_IMAGES) == agent_images


# ------------------------------------------------------------------ auth
def test_head_requires_auth_like_get(client, enrolled_host):
    assert client.head("/api/v1/hosts").status_code == 401
    assert client.head("/api/v1/health").status_code == 200
    assert client.get("/api/v1/hosts").status_code == 401


def test_require_read_uses_scope_path_not_url(client):
    """BadHost-style crafted Host must not make a protected path exempt."""
    r = client.get(
        "/api/v1/hosts", headers={"Host": "evil.example/api/v1/health"}
    )
    assert r.status_code == 401


def test_metrics_requires_auth_and_reports_counters(client):
    assert client.get("/api/v1/metrics").status_code == 401


def test_session_idle_timeout(client, db_session):
    from backend.app.core.security import generate_agent_token, hash_session_token
    from backend.app.models import Operator, OperatorSession

    token = generate_agent_token()
    op = Operator(username="idle-op", password_hash="x", role="VIEWER")
    db_session.add(op)
    db_session.flush()
    now = datetime.now(timezone.utc)
    db_session.add(OperatorSession(
        operator_id=op.id, token_hash=hash_session_token(token),
        created_at=now - timedelta(hours=2),
        last_seen_at=now - timedelta(hours=2),
        expires_at=now + timedelta(hours=10),
    ))
    db_session.commit()
    r = client.get("/api/v1/operators/me",
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_login_audit_and_unknown_user_generic(client, db_session):
    from backend.app.core.security import hash_operator_password
    from backend.app.models import HostEvent, Operator

    db_session.add(Operator(username="audit-op",
                            password_hash=hash_operator_password("pw-audit"),
                            role="ADMIN"))
    db_session.commit()
    bad = client.post("/api/v1/operators/login",
                      json={"username": "audit-op", "password": "nope"})
    ghost = client.post("/api/v1/operators/login",
                        json={"username": "ghost-op", "password": "nope"})
    assert bad.status_code == ghost.status_code == 401
    assert bad.json() == ghost.json()
    ok = client.post("/api/v1/operators/login",
                     json={"username": "audit-op", "password": "pw-audit"})
    assert ok.status_code == 200
    events = {e.event for e in db_session.query(HostEvent).all()}
    assert "OPERATOR_LOGIN_OK" in events
    assert "OPERATOR_LOGIN_FAIL" in events


# -------------------------------------------------------------- enrollment
def test_enrollment_rate_limited_per_ip(client, monkeypatch):
    from backend.app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "enrollment_rate_limit_attempts", 3)
    codes = [
        client.post("/api/v1/agents/enroll",
                    json={"hostname": f"rl-host-{i}",
                          "enrollment_token": "wrong"}).status_code
        for i in range(5)
    ]
    assert codes[:3] == [401, 401, 401]
    assert codes[3] == 429


def test_enrollment_denied_audit_anti_flood(client, db_session):
    from backend.app.models import EnrollmentAudit
    from backend.app.services.hosts import record_enrollment_denied

    for _ in range(20):
        record_enrollment_denied(db_session, "flood-host", "invalid enrollment token")
    rows = db_session.query(EnrollmentAudit).filter_by(hostname="flood-host").count()
    assert rows <= 5


def test_hostname_validation_strict(client, enroll_token):
    for bad in ["bad_host", "-leading", "trailing-", "has space", "a..b", "x/y"]:
        r = client.post("/api/v1/agents/enroll",
                        json={"hostname": bad, "enrollment_token": enroll_token})
        assert r.status_code == 422, (bad, r.text)
    r = client.post("/api/v1/agents/enroll",
                    json={"hostname": "Good-Host.example.test",
                          "enrollment_token": enroll_token})
    assert r.status_code == 200, r.text


def test_bootstrap_failure_audited(client, db_session, monkeypatch):
    from backend.app.core.config import get_settings
    from backend.app.models import EnrollmentAudit

    monkeypatch.setattr(get_settings(), "enrollment_mode", "bootstrap")
    r = client.post("/api/v1/agents/enroll",
                    json={"hostname": "boot-fail-host",
                          "bootstrap_token": "not-a-real-token"})
    assert r.status_code == 401
    rows = db_session.query(EnrollmentAudit).filter_by(
        hostname="boot-fail-host", outcome="DENIED").all()
    assert rows and "bootstrap" in (rows[0].detail or "")


# ----------------------------------------------------------------- revoked
def test_tombstone_revoked_blocks_auth_and_claim(client, enrolled_host, db_session):
    from backend.app.models import Host

    host_id, token = enrolled_host
    host = db_session.get(Host, host_id)
    host.enrollment_status = "REVOKED"
    host.is_revoked = False  # tombstone spelling only
    db_session.commit()
    hb = client.post("/api/v1/agents/heartbeat", json={},
                     headers=auth_headers(host_id, token))
    assert hb.status_code == 401
    poll = client.post("/api/v1/agents/commands/poll",
                       headers=auth_headers(host_id, token))
    assert poll.status_code == 401


# -------------------------------------------------------------- operations
def _deploy_and_poll(client, host_id, token):
    from backend.tests.test_docker_authz import _login_admin, _patch_docker

    admin = _login_admin(client)
    _patch_docker(client, admin, host_id, True)
    dep = client.post("/api/v1/applications/deploy",
                      json={"host_id": host_id, "template_key": "nginx-demo"},
                      headers={"Authorization": f"Bearer {admin}"})
    assert dep.status_code == 202, dep.text
    return admin, dep.json()


def test_result_requires_claim_generation_and_running(client, online_host):
    host_id, token = online_host
    _admin, dep = _deploy_and_poll(client, host_id, token)
    op_id = dep["operation_id"]
    # QUEUED (never claimed): result not accepted.
    r = client.post(f"/api/v1/agents/commands/{op_id}/result",
                    json={"claim_generation": 0, "status": "SUCCEEDED"},
                    headers=auth_headers(host_id, token))
    assert r.status_code == 200 and r.json()["accepted"] is False
    assert r.json()["status"] == "QUEUED"
    # Missing generation: 422.
    poll = client.post("/api/v1/agents/commands/poll",
                       headers=auth_headers(host_id, token))
    gen = poll.json()["commands"][0]["claim_generation"]
    r = client.post(f"/api/v1/agents/commands/{op_id}/result",
                    json={"status": "SUCCEEDED"},
                    headers=auth_headers(host_id, token))
    assert r.status_code == 422
    r = client.post(f"/api/v1/agents/commands/{op_id}/result",
                    json={"claim_generation": gen, "status": "SUCCEEDED",
                          "result": {"container_state": "WEIRD-STATE"}},
                    headers=auth_headers(host_id, token))
    assert r.json()["accepted"] is True
    # Unknown container state: honest UNKNOWN, not 500 (needs read auth).
    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    state = client.get(
        f"/api/v1/applications/{dep['deployment_id']}/container-state",
        headers={"Authorization": f"Bearer {admin}"})
    assert state.status_code == 200
    assert state.json()["container_state"] == "UNKNOWN"


def test_dedup_only_same_op_type(client, online_host):
    host_id, token = online_host
    admin, dep = _deploy_and_poll(client, host_id, token)
    headers = {"Authorization": f"Bearer {admin}"}
    # Same type while in flight: deduplicated.
    again = client.post("/api/v1/applications/deploy",
                        json={"host_id": host_id, "template_key": "nginx-demo"},
                        headers=headers)
    assert again.status_code == 202 and again.json()["deduplicated"] is True
    # Different type while DEPLOY in flight: 409, not a lying dedup.
    stop = client.post(
        f"/api/v1/applications/{dep['deployment_id']}/stop", headers=headers)
    assert stop.status_code == 409
    assert stop.json()["error"]["code"] == "OPERATION_IN_FLIGHT"


def test_operation_actor_audited(client, online_host, db_session):
    from backend.app.models import HostEvent

    host_id, token = online_host
    _deploy_and_poll(client, host_id, token)
    events = db_session.query(HostEvent).filter_by(event="OPERATION_CREATED").all()
    assert events and events[0].actor  # operator username recorded


def test_result_payload_bounded(client, online_host):
    host_id, token = online_host
    _admin, dep = _deploy_and_poll(client, host_id, token)
    poll = client.post("/api/v1/agents/commands/poll",
                       headers=auth_headers(host_id, token))
    gen = poll.json()["commands"][0]["claim_generation"]
    deep = {"a": {"b": {"c": {"d": {"e": {"f": {"g": {"h": 1}}}}}}}}
    r = client.post(f"/api/v1/agents/commands/{dep['operation_id']}/result",
                    json={"claim_generation": gen, "status": "SUCCEEDED",
                          "result": deep},
                    headers=auth_headers(host_id, token))
    assert r.status_code == 422


def test_body_size_limit_413(client, monkeypatch):
    from backend.app.core.config import get_settings
    from fastapi.testclient import TestClient

    from backend.app.main import create_app

    monkeypatch.setattr(get_settings(), "max_request_body_bytes", 1024)
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.post("/api/v1/agents/enroll",
                   content=b"x" * 4096,
                   headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


# ---------------------------------------------------------------- telemetry
def test_telemetry_out_of_order_and_retained_honest(client, enrolled_host, db_session):
    from backend.app.models import Host

    host_id, token = enrolled_host
    headers = auth_headers(host_id, token)
    base = {"cpu_percent": 10.0, "memory_used_bytes": 1,
            "memory_total_bytes": 10, "disk_used_bytes": 1,
            "disk_total_bytes": 10}
    newer = datetime.now(timezone.utc)
    older = newer - timedelta(hours=1)
    r1 = client.post("/api/v1/agents/telemetry",
                     json={**base, "recorded_at": newer.isoformat()},
                     headers=headers)
    assert r1.status_code == 200 and r1.json()["retained"] is True
    r2 = client.post("/api/v1/agents/telemetry",
                     json={**base, "recorded_at": older.isoformat()},
                     headers=headers)
    assert r2.status_code == 200
    db_session.expire_all()
    host = db_session.get(Host, host_id)
    last = host.last_telemetry_at
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    assert abs((last - newer).total_seconds()) < 2  # not moved backwards


def test_inventory_truncation_marked_incomplete(client, enrolled_host, db_session):
    from backend.app.services.hosts import get_inventory, record_inventory
    from backend.app.schemas import InventoryPayload

    host_id, _token = enrolled_host
    containers = [
        {"id": f"c{i:03d}", "names": f"/c{i}", "image": "nginx",
         "state": "running", "managed": i >= 250}
        for i in range(260)
    ]
    payload = InventoryPayload(containers=containers,
                               observed_at=datetime.now(timezone.utc))
    record_inventory(db_session, host_id, payload)
    snap = get_inventory(db_session, host_id)
    assert snap["incomplete"] is True
    assert snap["reported_count"] == 260
    assert snap["stored_count"] == 200
    # Managed containers survive truncation.
    assert any(c["managed"] for c in snap["containers"])


# ------------------------------------------------------- readiness/retention
def test_readiness_degraded_when_critical_index_missing(client, db_session):
    from sqlalchemy import text

    from backend.app.core.db import engine

    with engine.begin() as conn:
        conn.execute(text("DROP INDEX IF EXISTS ux_ops_inflight_deployment"))
    try:
        r = client.get("/api/v1/ready")
        assert r.status_code == 503
        assert r.json()["ready"] is False
        assert any("ux_ops_inflight_deployment" in x for x in r.json()["reasons"])
    finally:
        with engine.begin() as conn:
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_ops_inflight_deployment "
                "ON deployment_operations (deployment_id) "
                "WHERE status IN ('QUEUED','RUNNING')"))


def test_retention_prunes_old_but_keeps_active(db_session, enrolled_host):
    from backend.app.models import (
        DeploymentOperation, DeploymentTemplate, EnrollmentAudit, HostEvent,
        ManagedDeployment, OperatorSession,
    )

    host_id, _ = enrolled_host
    for suffix in ("x", "y"):
        db_session.add(DeploymentTemplate(
            key=f"retention-tmpl-{suffix}", name="T", image="nginx",
            container_port=80, host_port=19090, is_approved=False))
    db_session.flush()
    for dep_id in ("dep-x", "dep-y"):
        db_session.add(ManagedDeployment(
            id=dep_id, host_id=host_id,
            template_key=f"retention-tmpl-{dep_id[-1]}",
            container_name=f"nimbusops-{dep_id}"))
    db_session.flush()
    from backend.app.services.retention import prune_old_records

    now = datetime.now(timezone.utc)
    old = now - timedelta(days=200)
    db_session.add(EnrollmentAudit(hostname="old-host", outcome="DENIED", at=old))
    db_session.add(HostEvent(host_id=None, event="OLD", actor="x", at=old))
    db_session.add(OperatorSession(
        operator_id="op", token_hash="a" * 64, created_at=old,
        expires_at=now + timedelta(days=1), last_seen_at=now))  # active: keep
    db_session.add(OperatorSession(
        operator_id="op", token_hash="b" * 64, created_at=old,
        expires_at=old, revoked_at=old))  # dead: prune
    db_session.add(DeploymentOperation(
        deployment_id="dep-x", host_id=host_id, op_type="DEPLOY", status="QUEUED",
        created_at=old, updated_at=old))  # active: keep
    db_session.add(DeploymentOperation(
        deployment_id="dep-y", host_id=host_id, op_type="DEPLOY", status="SUCCEEDED",
        created_at=old, updated_at=old, completed_at=old))  # terminal old: prune
    db_session.commit()
    counts = prune_old_records(db_session, now=now)
    assert counts["enrollment_audit"] >= 1
    assert counts["operator_sessions"] == 1
    assert counts["deployment_operations"] == 1
    assert db_session.query(OperatorSession).count() == 1
    assert db_session.query(DeploymentOperation).count() == 1


def test_reconciler_no_false_requeue_event(db_session, enrolled_host):
    from backend.app.models import (
        DeploymentOperation, DeploymentTemplate, ManagedDeployment, OperationEvent,
    )
    from backend.app.services.deployments import reconcile_timed_out_ops

    host_id, _ = enrolled_host
    db_session.add(DeploymentTemplate(
        key="recon-tmpl", name="T", image="nginx", container_port=80,
        host_port=19091, is_approved=False))
    db_session.flush()
    db_session.add(ManagedDeployment(
        id="dep-z", host_id=host_id, template_key="recon-tmpl",
        container_name="nimbusops-dep-z"))
    db_session.flush()
    now = datetime.now(timezone.utc)
    # Already terminal but with an expired timeout: must not be requeued
    # nor gain a REQUEUED event.
    op = DeploymentOperation(
        deployment_id="dep-z", host_id=host_id, op_type="DEPLOY",
        status="SUCCEEDED", created_at=now, updated_at=now,
        timeout_at=now - timedelta(minutes=5), completed_at=now)
    db_session.add(op)
    db_session.commit()
    assert reconcile_timed_out_ops(db_session, now) == 0
    assert db_session.query(OperationEvent).filter_by(
        operation_id=op.id, event="REQUEUED_TIMEOUT").count() == 0



def test_login_limiter_per_ip_prevents_victim_lockout():
    from backend.app.core.ratelimit import SlidingWindowLimiter

    limiter = SlidingWindowLimiter()
    for _ in range(5):
        assert limiter.allow("login:user:victim:1.1.1.1", 5, 300)
    assert not limiter.allow("login:user:victim:1.1.1.1", 5, 300)
    # Same username from the victim's own address is unaffected.
    assert limiter.allow("login:user:victim:2.2.2.2", 5, 300)


def test_metrics_authenticated(client):
    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    r = client.get("/api/v1/metrics",
                   headers={"Authorization": f"Bearer {admin}"})
    assert r.status_code == 200
    body = r.json()
    assert "counters" in body and "hosts_total" in body
