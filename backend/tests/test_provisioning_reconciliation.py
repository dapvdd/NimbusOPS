"""Local product-path reproduction; never opens the historical acceptance DB."""

import json

import pytest
from sqlalchemy import select

from backend.app.models import BootstrapToken
from backend.app.models.provisioning import ProvisioningEvent, ProvisioningOwnership
from backend.app.provisioning import ssh, worker
from backend.app.services.provisioning import confirm_plan, save_plan
from backend.tests.test_operator_auth import _login, _seed_operator


@pytest.fixture()
def admitted_failure(client, db_session, monkeypatch):
    from backend.app.api import provisioning

    op = _seed_operator(db_session, role="ADMIN")
    headers = {"Authorization": "Bearer " + _login(client).json()["session_token"]}
    target = ssh.Target(
        "recovery",
        "192.0.2.10",
        "installer",
        "recovery-vm",
        "/unused/key",
        "/unused/known",
        "b" * 32,
    )
    facts = {"hostname": target.hostname}
    monkeypatch.setattr(provisioning, "configured_targets", lambda: {target.id: target})
    monkeypatch.setattr(provisioning, "preflight", lambda _: facts)
    monkeypatch.setattr(worker, "preflight", lambda _: facts)

    def failed_install(*args):
        job.fixture_token = args[2]
        raise ssh.InstallOutcomeUnknown(
            evidence=ssh.InstallEvidence(
                ("LOCK_ACQUIRED", "INSTALLER_STARTED"), 42, 42, "TRANSPORT_FAILED"
            )
        )

    monkeypatch.setattr(worker, "install", failed_install)
    plan = save_plan(db_session, op.id, target, facts)
    job = confirm_plan(db_session, op.id, target, plan.id, plan.plan_hash)
    worker.run_once(db_session, {target.id: target}, "https://fixture.example")
    db_session.refresh(job)
    assert job.step == "INSTALL_ADMITTED" and job.reconciliation_required
    return job, target, headers


def new_job(client, target, headers, key):
    plan = client.post(
        "/api/v1/provisioning/preflight", headers=headers, json={"target_id": target.id}
    )
    assert plan.status_code == 200, plan.text
    return client.post(
        "/api/v1/provisioning/confirm",
        headers=headers,
        json={
            "target_id": target.id,
            "validation_id": plan.json()["validation_id"],
            "approval_hash": plan.json()["approval_hash"],
            "confirmed": True,
            "idempotency_key": key,
        },
    )


def test_admitted_failure_reconciles_and_accepts_new_job(
    client, db_session, admitted_failure
):
    job, target, headers = admitted_failure
    assert new_job(client, target, headers, "blocked").status_code == 409
    url = f"/api/v1/provisioning/jobs/{job.id}/reconcile"
    response = client.post(url, headers=headers)
    assert response.status_code == 200, response.text
    assert client.post(url, headers=headers).json() == response.json()
    accepted = new_job(client, target, headers, "replacement")
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["id"] != job.id
    # Repeating an old reconciliation must not release the replacement owner.
    assert client.post(url, headers=headers).status_code == 200
    db_session.expire_all()
    owner = db_session.get(ProvisioningOwnership, target.id)
    assert owner.owner_job_id == accepted.json()["id"]
    assert owner.disposition == "HELD" and owner.generation == 2
    history = client.get(f"/api/v1/provisioning/jobs/{job.id}", headers=headers).json()
    assert history["state"] == "FAILED" and not history["reconciliation_required"]
    assert sum(e["code"] == "RECONCILED_NO_ENROLLMENT" for e in history["events"]) == 1
    token = db_session.get(
        BootstrapToken, json.loads(job.plan_json)["bootstrap_token_id"]
    )
    assert token.revoked_at is not None and token.consumed_at is None
    late_enroll = client.post(
        "/api/v1/agents/enroll",
        json={"hostname": target.hostname, "bootstrap_token": job.fixture_token},
    )
    assert late_enroll.status_code == 401
    print(
        "PRODUCT FLOW: admitted failure -> confirm 409 -> reconcile 200 -> "
        "confirm 202; old job FAILED, one audit event, replacement HELD generation 2"
    )


@pytest.mark.parametrize(
    "detail",
    [
        None,
        {},
        {"transport_exit_status": 255},
        {"installer_exit_status": 42, "transport_exit_status": 255},
        {"installer_exit_status": 0, "transport_exit_status": 0},
    ],
)
def test_insufficient_exit_evidence_retains_reservation(
    client, db_session, admitted_failure, detail
):
    job, target, headers = admitted_failure
    event = db_session.scalar(
        select(ProvisioningEvent).where(
            ProvisioningEvent.job_id == job.id,
            ProvisioningEvent.code == "INSTALL_TRANSPORT_FAILED",
        )
    )
    event.safe_detail_json = json.dumps(detail)
    db_session.commit()
    assert (
        client.post(
            f"/api/v1/provisioning/jobs/{job.id}/reconcile", headers=headers
        ).status_code
        == 409
    )
    db_session.expire_all()
    assert db_session.get(ProvisioningOwnership, target.id).disposition == "HELD"


def test_active_worker_prevents_reconciliation(client, db_session, admitted_failure):
    job, target, headers = admitted_failure
    database = str(db_session.get_bind().url)
    with worker.worker_lock(database) as acquired:
        assert acquired
        assert (
            client.post(
                f"/api/v1/provisioning/jobs/{job.id}/reconcile", headers=headers
            ).status_code
            == 409
        )
    db_session.expire_all()
    assert db_session.get(ProvisioningOwnership, target.id).disposition == "HELD"


def test_admin_cancellation_revokes_without_releasing_unverified_job(
    client, db_session, admitted_failure, monkeypatch
):
    job, target, headers = admitted_failure
    monkeypatch.setenv("NIMBUSOPS_LEGACY_CANCEL_JOB", job.id)
    outcome = db_session.scalar(select(ProvisioningEvent).where(
        ProvisioningEvent.job_id == job.id,
        ProvisioningEvent.code == "INSTALL_TRANSPORT_FAILED",
    ))
    outcome.safe_detail_json = '{"transport_exit_status":255}'
    db_session.commit()
    url = f"/api/v1/provisioning/jobs/{job.id}/administrative-cancellation"
    assert client.post(url, json={"reason": "EXIT_RECORD_UNAVAILABLE"}).status_code == 401
    response = client.post(url, headers=headers, json={"reason": "EXIT_RECORD_UNAVAILABLE"})
    assert response.status_code == 200, response.text
    assert response.json()["disposition"] == "AWAITING_VERIFIED_CLEANUP"
    assert client.post(url, headers=headers, json={"reason": "EXIT_RECORD_UNAVAILABLE"}).json() == response.json()
    assert client.post(url + "/completion", headers=headers).status_code == 409
    db_session.expire_all()
    assert db_session.get(ProvisioningOwnership, target.id).disposition == "HELD"
    token = db_session.get(BootstrapToken, json.loads(job.plan_json)["bootstrap_token_id"])
    assert token.revoked_at is not None and token.consumed_at is None
    audit = db_session.scalars(select(ProvisioningEvent).where(
        ProvisioningEvent.job_id == job.id, ProvisioningEvent.code == "ADMIN_CANCELLATION_APPROVED",
    )).all()
    assert len(audit) == 1 and audit[0].actor_id == job.requester_id
    assert json.loads(audit[0].safe_detail_json)["reason"] == "EXIT_RECORD_UNAVAILABLE"
    assert new_job(client, target, headers, "still-held").status_code == 409
    from subprocess import CompletedProcess

    expected_receipt = f"NIMBUSOPS/CANCEL/1 {job.id} {target.id} 1 {target.machine_id}\n"
    monkeypatch.setattr(ssh, "_run_install", lambda *args, **kwargs: CompletedProcess(
        args, 0, expected_receipt.replace(" 1 ", " 2 "), "",
    ))
    assert client.post(url + "/completion", headers=headers).status_code == 409
    monkeypatch.setattr(ssh, "_run_install", lambda *args, **kwargs: CompletedProcess(
        args, 0, expected_receipt, "",
    ))
    completion = client.post(url + "/completion", headers=headers)
    assert completion.status_code == 200, completion.text
    assert completion.json()["disposition"] == "CANCELLED"
    history = client.get(url.rsplit("/", 1)[0], headers=headers).json()
    assert history["state"] == "CANCELLED"
    assert history["events"][-1]["code"] == "ADMIN_CANCELLATION_VERIFIED"
    assert len(history["events"][-1]["safe_detail"]["receipt_sha256"]) == 64
    replacement = new_job(client, target, headers, "after-cancel")
    assert replacement.status_code == 202
    assert client.post(url + "/completion", headers=headers).json() == completion.json()
    db_session.expire_all()
    owner = db_session.get(ProvisioningOwnership, target.id)
    assert owner.owner_job_id == replacement.json()["id"] and owner.generation == 2


@pytest.mark.parametrize("recoverable", [False, True])
def test_exit_255_after_admission_never_redispatches(client, db_session, monkeypatch, recoverable):
    import subprocess

    monkeypatch.setenv("NIMBUSOPS_DURABLE_INSTALL", "1")
    op = _seed_operator(db_session, role="ADMIN")
    headers = {"Authorization": "Bearer " + _login(client).json()["session_token"]}
    target = ssh.Target(
        "disconnect", "192.0.2.10", "installer", "disconnect-vm",
        "/unused/key", "/unused/known", "b" * 32,
    )
    facts = {"hostname": target.hostname}
    monkeypatch.setattr(worker, "preflight", lambda _: facts)
    plan = save_plan(db_session, op.id, target, facts)
    job = confirm_plan(db_session, op.id, target, plan.id, plan.plan_hash)
    dispatches = 0
    binding = None

    def disconnected(argv, *, input, timeout):
        nonlocal dispatches, binding
        if timeout == 10:
            if recoverable and binding is not None and input == binding + "\n":
                return subprocess.CompletedProcess(argv, 0, f"NIMBUSOPS/2 {binding} 42\n")
            return subprocess.CompletedProcess(argv, 73, "")
        dispatches += 1
        binding = input.splitlines()[0] if len(input.splitlines()) == 2 else None
        return subprocess.CompletedProcess(
            argv, 255, "NIMBUSOPS/1 LOCK_ACQUIRED\nNIMBUSOPS/1 INSTALLER_STARTED\n"
        )

    monkeypatch.setattr(ssh, "_run_install", disconnected)
    for _ in range(3):
        worker.run_once(db_session, {target.id: target}, "https://fixture.example")

    url = f"/api/v1/provisioning/jobs/{job.id}"
    status = client.get(url, headers=headers).json()
    assert status["step"] == "INSTALL_ADMITTED"
    assert status["reconciliation_allowed"] is recoverable and not status["retry_allowed"]
    proofs = [item["safe_detail"] for item in status["events"]
              if item["code"] == "INSTALL_REMOTE_FAILURE_PROVEN"]
    assert proofs == ([{"installer_exit_status": 42}] if recoverable else [])
    assert client.post(url + "/reconcile", headers=headers).status_code == (200 if recoverable else 409)
    assert dispatches == 1
    db_session.expire_all()
    assert db_session.get(ProvisioningOwnership, target.id).disposition == ("RELEASED" if recoverable else "HELD")


def test_eligibility_rejects_mismatched_ownership_generation(
    client, db_session, admitted_failure
):
    job, target, headers = admitted_failure
    owner = db_session.get(ProvisioningOwnership, target.id)
    owner.generation += 1
    db_session.commit()
    url = f"/api/v1/provisioning/jobs/{job.id}"
    assert not client.get(url, headers=headers).json()["reconciliation_allowed"]
    assert client.post(url + "/reconcile", headers=headers).status_code == 409


def test_consumed_token_prevents_release(client, db_session, admitted_failure):
    from datetime import datetime, timezone

    job, target, headers = admitted_failure
    token = db_session.get(
        BootstrapToken, json.loads(job.plan_json)["bootstrap_token_id"]
    )
    token.consumed_at = datetime.now(timezone.utc)
    db_session.commit()
    assert (
        client.post(
            f"/api/v1/provisioning/jobs/{job.id}/reconcile", headers=headers
        ).status_code
        == 409
    )
    db_session.expire_all()
    assert db_session.get(ProvisioningOwnership, target.id).disposition == "HELD"


def test_reconciliation_requires_authentication(client):
    assert client.post("/api/v1/provisioning/jobs/missing/reconcile").status_code == 401


@pytest.mark.parametrize("role,expected", [("VIEWER", 403), ("ADMIN", 404)])
def test_other_operator_cannot_reconcile(
    client, db_session, admitted_failure, role, expected
):
    job, _, _ = admitted_failure
    _seed_operator(db_session, username="other", role=role)
    headers = {
        "Authorization": "Bearer "
        + _login(client, username="other").json()["session_token"]
    }
    assert (
        client.post(
            f"/api/v1/provisioning/jobs/{job.id}/reconcile", headers=headers
        ).status_code
        == expected
    )


def test_reconciliation_and_enrollment_race(client, db_session, admitted_failure):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    job, target, headers = admitted_failure
    barrier = Barrier(2)

    def enroll():
        barrier.wait()
        return client.post(
            "/api/v1/agents/enroll",
            json={"hostname": target.hostname, "bootstrap_token": job.fixture_token},
        )

    def reconcile():
        barrier.wait()
        return client.post(
            f"/api/v1/provisioning/jobs/{job.id}/reconcile", headers=headers
        )

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(enroll), pool.submit(reconcile)
        enrolled, reconciled = a.result(), b.result()
    assert (enrolled.status_code == 200) != (reconciled.status_code == 200)
    db_session.expire_all()
    owner = db_session.get(ProvisioningOwnership, target.id)
    assert owner.disposition == ("HELD" if enrolled.status_code == 200 else "RELEASED")


def test_reconciliation_and_confirmation_race(client, db_session, admitted_failure):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    job, target, headers = admitted_failure
    barrier = Barrier(2)

    def confirm():
        barrier.wait()
        return new_job(client, target, headers, "racing-confirm")

    def reconcile():
        barrier.wait()
        return client.post(
            f"/api/v1/provisioning/jobs/{job.id}/reconcile", headers=headers
        )

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(confirm), pool.submit(reconcile)
        confirmed, reconciled = a.result(), b.result()
    assert reconciled.status_code == 200
    assert confirmed.status_code in (202, 409)
    if confirmed.status_code == 409:
        confirmed = new_job(client, target, headers, "after-race")
    assert confirmed.status_code == 202
    db_session.expire_all()
    owner = db_session.get(ProvisioningOwnership, target.id)
    assert owner.disposition == "HELD" and owner.owner_job_id == confirmed.json()["id"]


def test_concurrent_reconciliation_is_idempotent(client, db_session, admitted_failure):
    from concurrent.futures import ThreadPoolExecutor

    job, target, headers = admitted_failure
    url = f"/api/v1/provisioning/jobs/{job.id}/reconcile"
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: client.post(url, headers=headers), range(2)))
    assert all(r.status_code in (200, 409) for r in results)
    assert any(r.status_code == 200 for r in results)
    assert client.post(url, headers=headers).status_code == 200
    db_session.expire_all()
    events = db_session.scalars(
        select(ProvisioningEvent).where(
            ProvisioningEvent.job_id == job.id,
            ProvisioningEvent.code == "RECONCILED_NO_ENROLLMENT",
        )
    ).all()
    assert len(events) == 1 and events[0].actor_id == job.requester_id


def test_audit_failure_rolls_back_release_and_revocation(
    client, db_session, admitted_failure
):
    from sqlalchemy import event
    from backend.app.core.db import engine

    job, target, headers = admitted_failure

    def reject_audit(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO provisioning_events"):
            raise RuntimeError("fixture audit storage failure")

    event.listen(engine, "before_cursor_execute", reject_audit)
    try:
        with pytest.raises(RuntimeError, match="fixture audit storage failure"):
            client.post(
                f"/api/v1/provisioning/jobs/{job.id}/reconcile", headers=headers
            )
    finally:
        event.remove(engine, "before_cursor_execute", reject_audit)
    db_session.expire_all()
    assert db_session.get(ProvisioningOwnership, target.id).disposition == "HELD"
    token = db_session.get(
        BootstrapToken, json.loads(job.plan_json)["bootstrap_token_id"]
    )
    assert token.revoked_at is None
    assert job.reconciliation_required
