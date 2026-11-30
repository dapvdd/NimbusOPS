"""Explicit ADMIN cancellation for a configured legacy attempt with no exit record."""

import json
import os
from datetime import UTC, datetime

from sqlalchemy import false, func, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from ..models import BootstrapToken, Host
from ..models.provisioning import (
    ProvisioningEvent, ProvisioningJob, ProvisioningOwnership, ProvisioningTarget,
)
from ..provisioning import ssh
from ..provisioning.worker import worker_lock
from .provisioning import _proven_installer_failure, now_ms, policy_hash, release_for_retry

APPROVED = "ADMIN_CANCELLATION_APPROVED"
COMPLETED = "ADMIN_CANCELLATION_VERIFIED"
REASON = "EXIT_RECORD_UNAVAILABLE"


def administrative_cancellation(
    db: Session, job_id: str, actor_id: str, targets: dict[str, ssh.Target], *, complete: bool,
) -> dict[str, str]:
    if job_id != os.environ.get("NIMBUSOPS_LEGACY_CANCEL_JOB"):
        raise ValueError("JOB_NOT_FOUND")
    bind = db.get_bind()
    database = str(bind.url if isinstance(bind, Engine) else bind.engine.url)
    with worker_lock(database) as acquired:
        if not acquired:
            raise ValueError("INSTALLER_OR_WORKER_ACTIVE")
        db.execute(update(ProvisioningOwnership).where(false()).values(
            generation=ProvisioningOwnership.generation,
        ))
        db.expire_all()
        job = db.get(ProvisioningJob, job_id)
        if job is None or job.requester_id != actor_id:
            raise ValueError("JOB_NOT_FOUND")
        prior = {event.code: event for event in db.scalars(select(ProvisioningEvent).where(
            ProvisioningEvent.job_id == job.id,
            ProvisioningEvent.code.in_((APPROVED, COMPLETED)),
        ))}
        pending = {"target_id": job.target_id, "disposition": "AWAITING_VERIFIED_CLEANUP"}
        done = {"target_id": job.target_id, "disposition": "CANCELLED"}
        if COMPLETED in prior or (not complete and APPROVED in prior):
            db.rollback()
            return done if COMPLETED in prior else pending

        plan = json.loads(job.plan_json)
        target = targets.get(job.target_id)
        row = db.get(ProvisioningTarget, job.target_id)
        owner = db.get(ProvisioningOwnership, job.target_id)
        token_id = plan.get("bootstrap_token_id")
        token = db.get(BootstrapToken, token_id) if token_id else None
        if (
            job.state not in ("FAILED", "VERIFYING") or job.operation != "INSTALL"
            or job.step != "INSTALL_ADMITTED" or not job.reconciliation_required
            or job.expected_host_id is not None or plan.get("install_result_binding") is not None
            or _proven_installer_failure(db, job, plan) is not None
            or target is None or policy_hash(target) != plan.get("policy_hash")
            or row is None or row.host_id is not None
            or row.canonical_key != "ssh-machine:" + target.machine_id
            or owner is None or owner.host_id is not None or owner.disposition != "HELD"
            or owner.owner_job_id != job.id or owner.generation != plan.get("ownership_generation")
            or token is None or token.hostname != target.hostname
            or token.consumed_at is not None or token.consumed_by is not None
            or db.scalar(select(Host.id).where(Host.hostname == target.hostname)) is not None
        ):
            raise ValueError("UNSAFE_ADMIN_CANCELLATION")

        stamp = now_ms()
        evidence: dict[str, str | int] = {"reason": REASON, "ownership_generation": owner.generation}
        if complete:
            approval = prior.get(APPROVED)
            if (approval is None or token.revoked_at is None or not job.dispatch_blocked
                    or json.loads(approval.safe_detail_json or "{}").get("ownership_generation") != owner.generation):
                raise ValueError("CANCELLATION_APPROVAL_REQUIRED")
            receipt = ssh.verify_legacy_cleanup(target, job.id, owner.generation)
            if receipt is None:
                raise ValueError("VERIFIED_CLEANUP_REQUIRED")
            evidence.update(receipt_sha256=receipt, approval_sequence=approval.sequence)
            if not release_for_retry(db, job.target_id, job.id, owner.generation):
                raise ValueError("OWNERSHIP_CHANGED")
            job.state = "CANCELLED"
            job.reason_code = COMPLETED
            job.completed_at = stamp
            job.reconciliation_required = False
        else:
            token.revoked_at = token.revoked_at or datetime.now(UTC)
            job.cancel_requested_at = stamp
            job.dispatch_blocked = True
            job.reason_code = APPROVED
        job.updated_at = stamp
        sequence = db.scalar(select(func.max(ProvisioningEvent.sequence)).where(
            ProvisioningEvent.job_id == job.id,
        )) or 0
        db.add(ProvisioningEvent(
            job_id=job.id, sequence=sequence + 1, at=stamp, actor_kind="OPERATOR",
            actor_id=actor_id, code=COMPLETED if complete else APPROVED,
            state=job.state, step=job.step, safe_detail_json=json.dumps(evidence),
        ))
        db.commit()
        return done if complete else pending
