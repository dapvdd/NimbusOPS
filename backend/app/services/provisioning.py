"""Durable plans and atomic confirmation using the existing provisioning schema."""

import hashlib
import json
import logging
import os
import time
from dataclasses import asdict
from typing import cast
from uuid import uuid4

from sqlalchemy import false, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from ..models import Host
from ..models.provisioning import (
    ProvisioningConnection,
    ProvisioningEvent,
    ProvisioningJob,
    ProvisioningOwnership,
    ProvisioningRequest,
    ProvisioningTarget,
    ProvisioningValidation,
)
from ..provisioning.ssh import Target

logger = logging.getLogger("nimbusops.provisioning")

# F4: Add Server approval plan TTL. Previously hardcoded at 300_000 ms
# (5 minutes), too short for a self-service operator to review facts and
# confirm. Default is now 30 minutes; NIMBUSOPS_APPROVAL_TTL_MS overrides it.
# Out-of-range or unparseable values fall back to the default with a warning
# instead of crashing startup. Bounds keep the approval window honest:
# one minute is the shortest reviewable window, one hour the longest an
# unconsumed plan may stay valid. The approval hash/dedup mechanism itself
# is unchanged.
APPROVAL_TTL_MIN_MS = 60_000
APPROVAL_TTL_MAX_MS = 3_600_000
APPROVAL_TTL_DEFAULT_MS = 1_800_000


def approval_ttl_ms() -> int:
    """Active approval-plan TTL in milliseconds (env-configurable, validated)."""
    raw = os.environ.get("NIMBUSOPS_APPROVAL_TTL_MS")
    if raw is None:
        return APPROVAL_TTL_DEFAULT_MS
    if raw.strip() == "":
        logger.warning(
            "NIMBUSOPS_APPROVAL_TTL_MS is set but empty; using the default %d ms",
            APPROVAL_TTL_DEFAULT_MS,
        )
        return APPROVAL_TTL_DEFAULT_MS
    try:
        value = int(raw.strip())
    except ValueError:
        logger.warning(
            "NIMBUSOPS_APPROVAL_TTL_MS=%r is not an integer; using the default %d ms",
            raw,
            APPROVAL_TTL_DEFAULT_MS,
        )
        return APPROVAL_TTL_DEFAULT_MS
    if not (APPROVAL_TTL_MIN_MS <= value <= APPROVAL_TTL_MAX_MS):
        logger.warning(
            "NIMBUSOPS_APPROVAL_TTL_MS=%d outside the sane range [%d, %d]; "
            "using the default %d ms",
            value,
            APPROVAL_TTL_MIN_MS,
            APPROVAL_TTL_MAX_MS,
            APPROVAL_TTL_DEFAULT_MS,
        )
        return APPROVAL_TTL_DEFAULT_MS
    return value


def now_ms() -> int:
    return int(time.time() * 1000)


def policy_hash(target: Target) -> str:
    return hashlib.sha256(
        json.dumps(asdict(target), sort_keys=True).encode()
    ).hexdigest()


def save_plan(
    db: Session, actor_id: str, target: Target, facts: dict[str, str]
) -> ProvisioningValidation:
    """Persist reviewed facts, never credentials or credential references."""
    if db.scalar(select(Host).where(Host.hostname == target.hostname)):
        raise ValueError("EXISTING_HOST_IDENTITY")
    connection = db.get(ProvisioningConnection, target.id)
    digest = policy_hash(target)
    if connection is None:
        connection = ProvisioningConnection(
            id=target.id,
            provider="GENERIC_LINUX",
            display_name=target.id,
            policy_hash=digest,
            enabled=True,
        )
        db.add(connection)
        db.flush()
    connection.policy_hash = digest
    row = db.get(ProvisioningTarget, target.id)
    if row is None:
        row = ProvisioningTarget(
            id=target.id,
            connection_id=target.id,
            canonical_key="ssh-machine:" + target.machine_id,
            discovered_at=now_ms(),
        )
        db.add(row)
        db.flush()
    if row.canonical_key != "ssh-machine:" + target.machine_id:
        raise ValueError("TARGET_BINDING_CHANGED")
    plan_json = json.dumps(
        {
            "facts": facts,
            "policy_hash": digest,
            "hostname": target.hostname,
            "mode": "telemetry-only",
        },
        sort_keys=True,
    )
    plan = ProvisioningValidation(
        target_id=row.id,
        actor_id=actor_id,
        plan_json=plan_json,
        plan_hash=hashlib.sha256(plan_json.encode()).hexdigest(),
        config_revision=1,
        mapping_revision=0,
        observed_identity_hash=hashlib.sha256(target.machine_id.encode()).hexdigest(),
        created_at=now_ms(),
        expires_at=now_ms() + approval_ttl_ms(),
    )
    db.add(plan)
    db.commit()
    return plan


def confirmation_hash(target_id: str, validation_id: str, approval_hash: str) -> str:
    return hashlib.sha256(
        json.dumps([target_id, validation_id, approval_hash]).encode()
    ).hexdigest()


def recover_confirmation(
    db: Session, actor_id: str, key: str, request_hash: str | None = None
) -> ProvisioningJob | None:
    request = db.get(ProvisioningRequest, (actor_id, "ssh-confirm", key))
    if request is None:
        return None
    if request_hash is not None and request.request_hash != request_hash:
        raise ValueError("IDEMPOTENCY_KEY_CONFLICT")
    job = db.get(ProvisioningJob, request.job_id)
    if job is None or job.requester_id != actor_id:
        raise ValueError("JOB_NOT_FOUND")
    return job


def confirm_plan(
    db: Session,
    actor_id: str,
    target: Target,
    validation_id: str,
    approval_hash: str,
    *,
    idempotency_key: str | None = None,
) -> ProvisioningJob:
    """One-shot approval and exclusive target reservation in one transaction."""
    digest = confirmation_hash(target.id, validation_id, approval_hash)
    if idempotency_key is not None:
        recovered = recover_confirmation(db, actor_id, idempotency_key, digest)
        if recovered is not None:
            return recovered
    db.execute(
        update(ProvisioningOwnership)
        .where(false())
        .values(generation=ProvisioningOwnership.generation)
    )
    if idempotency_key is not None:
        recovered = recover_confirmation(db, actor_id, idempotency_key, digest)
        if recovered is not None:
            return recovered
    plan = db.get(ProvisioningValidation, validation_id)
    if (
        plan is None
        or plan.actor_id != actor_id
        or plan.target_id != target.id
        or plan.expires_at <= now_ms()
        or plan.plan_hash != approval_hash
        or plan.consumed_by_job_id is not None
        or json.loads(plan.plan_json)["policy_hash"] != policy_hash(target)
    ):
        raise ValueError("APPROVAL_INVALID_OR_EXPIRED")
    if db.scalar(select(Host).where(Host.hostname == target.hostname)):
        raise ValueError("EXISTING_HOST_IDENTITY")
    job_id = str(uuid4())
    from .enrollment import check_onboarding_ownership, normalize_hostname
    from ..core.errors import ApiError

    try:
        check_onboarding_ownership(db, normalize_hostname(target.hostname))
    except ApiError:
        raise ValueError("TARGET_ALREADY_RESERVED") from None
    claimed = db.execute(
        update(ProvisioningValidation)
        .where(
            ProvisioningValidation.id == plan.id,
            ProvisioningValidation.consumed_by_job_id.is_(None),
            ProvisioningValidation.expires_at > now_ms(),
        )
        .values(consumed_by_job_id=job_id)
    )
    if cast(CursorResult[tuple[()]], claimed).rowcount != 1:
        db.rollback()
        if idempotency_key is not None:
            recovered = recover_confirmation(db, actor_id, idempotency_key, digest)
            if recovered is not None:
                return recovered
        raise ValueError("APPROVAL_ALREADY_CONSUMED")
    stamp = now_ms()
    job = ProvisioningJob(
        id=job_id,
        target_id=target.id,
        operation="INSTALL",
        validation_id=plan.id,
        requester_id=actor_id,
        approval_hash=approval_hash,
        approved_at=stamp,
        approval_expires_at=plan.expires_at,
        plan_json=plan.plan_json,
        deadline_at=stamp + 900_000,
        created_at=stamp,
        updated_at=stamp,
    )
    db.add(job)
    if idempotency_key is not None:
        db.add(
            ProvisioningRequest(
                actor_id=actor_id,
                route_scope="ssh-confirm",
                idempotency_key=idempotency_key,
                request_hash=digest,
                job_id=job_id,
            )
        )
    ownership = db.get(ProvisioningOwnership, target.id)
    if ownership is None:
        db.add(
            ProvisioningOwnership(
                target_id=target.id, owner_job_id=job_id, acquired_at=stamp
            )
        )
    else:
        reserved = db.execute(
            update(ProvisioningOwnership)
            .where(
                ProvisioningOwnership.target_id == target.id,
                ProvisioningOwnership.disposition == "RELEASED",
            )
            .values(
                owner_job_id=job_id,
                disposition="HELD",
                generation=ProvisioningOwnership.generation + 1,
                acquired_at=stamp,
                released_at=None,
            )
        )
        if cast(CursorResult[tuple[()]], reserved).rowcount != 1:
            db.rollback()
            raise ValueError("TARGET_ALREADY_RESERVED")
    db.add(
        ProvisioningEvent(
            job_id=job_id,
            sequence=1,
            at=stamp,
            actor_kind="OPERATOR",
            actor_id=actor_id,
            code="INSTALL_APPROVED",
            state="PENDING",
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if idempotency_key is not None:
            recovered = recover_confirmation(db, actor_id, idempotency_key, digest)
            if recovered is not None:
                return recovered
        raise ValueError("TARGET_ALREADY_RESERVED") from None
    return job


def retry_plan(db: Session, job_id: str, actor_id: str) -> str:
    """Release only a proven pre-dispatch failure; require new preflight/approval.

    Admitted/unknown outcomes are deliberately not automatically recoverable.
    """
    job = db.get(ProvisioningJob, job_id)
    if (
        job is None
        or job.requester_id != actor_id
        or job.state != "FAILED"
        or job.reconciliation_required
        or job.step != "REVALIDATE"
        or "bootstrap_token_id" in json.loads(job.plan_json)
    ):
        raise ValueError("UNSAFE_RETRY_REQUIRES_RECONCILIATION")
    ownership = db.get(ProvisioningOwnership, job.target_id)
    if ownership is None or ownership.owner_job_id != job.id:
        raise ValueError("OWNERSHIP_CHANGED")
    # Keep ownership history. confirm_plan reuses released rows atomically.
    if not release_for_retry(db, job.target_id, job.id, ownership.generation):
        db.rollback()
        raise ValueError("OWNERSHIP_CHANGED")
    db.commit()
    return job.target_id


def release_for_retry(
    db: Session, target_id: str, job_id: str, generation: int
) -> bool:
    result = db.execute(
        update(ProvisioningOwnership)
        .where(
            ProvisioningOwnership.target_id == target_id,
            ProvisioningOwnership.owner_job_id == job_id,
            ProvisioningOwnership.generation == generation,
            ProvisioningOwnership.disposition == "HELD",
        )
        .values(disposition="RELEASED", released_at=now_ms())
    )
    return cast(CursorResult[tuple[()]], result).rowcount == 1


def reconciliation_eligibility(db: Session, job: ProvisioningJob) -> bool:
    """Read-only projection of the proof required by reconcile_admitted_failure."""
    from ..models import BootstrapToken
    from .enrollment import normalize_hostname

    if job.operation != "INSTALL" or job.step != "INSTALL_ADMITTED":
        return False
    if job.state not in ("VERIFYING", "FAILED") or not job.reconciliation_required:
        return False
    if job.expected_host_id is not None or job.cancel_requested_at is not None:
        return False
    if db.scalar(
        select(ProvisioningEvent)
        .where(ProvisioningEvent.job_id == job.id,
               ProvisioningEvent.code == "RECONCILED_NO_ENROLLMENT")
        .limit(1)
    ) is not None:
        return False
    plan = json.loads(job.plan_json)
    token = (db.get(BootstrapToken, plan.get("bootstrap_token_id"))
             if plan.get("bootstrap_token_id") else None)
    owner = db.get(ProvisioningOwnership, job.target_id)
    target = db.get(ProvisioningTarget, job.target_id)
    hostname = normalize_hostname(plan.get("hostname", ""))
    if (not hostname or token is None or token.hostname != hostname
            or token.consumed_at is not None or token.consumed_by is not None
            or owner is None or owner.owner_job_id != job.id
            or owner.generation != plan.get("ownership_generation")
            or owner.disposition != "HELD" or owner.host_id is not None
            or target is None or target.host_id is not None
            or db.scalar(select(Host.id).where(Host.hostname == hostname)) is not None):
        return False
    return _proven_installer_failure(db, job, plan) is not None


def _proven_installer_failure(
    db: Session, job: ProvisioningJob, plan: dict[str, object],
) -> ProvisioningEvent | None:
    outcome = db.scalar(
        select(ProvisioningEvent)
        .where(ProvisioningEvent.job_id == job.id,
               ProvisioningEvent.actor_kind == "WORKER",
               ProvisioningEvent.code.in_(("INSTALL_COMPLETED", "INSTALL_TIMED_OUT",
                                            "INSTALL_CANCELLED", "INSTALL_TRANSPORT_FAILED",
                                            "INSTALL_REMOTE_FAILURE_PROVEN")))
        .order_by(ProvisioningEvent.sequence.desc()).limit(1)
    )
    try:
        detail = json.loads(outcome.safe_detail_json or "{}") if outcome else {}
    except (ValueError, TypeError):
        return None
    status = detail.get("installer_exit_status") if isinstance(detail, dict) else None
    if outcome is None or type(status) is not int or not 1 <= status <= 254:
        return None
    if plan.get("install_result_binding"):
        return outcome if outcome.code == "INSTALL_REMOTE_FAILURE_PROVEN" else None
    if (outcome.code == "INSTALL_TRANSPORT_FAILED"
            and type(detail.get("transport_exit_status")) is int
            and detail["transport_exit_status"] == status):
        return outcome
    return None


def reconcile_admitted_failure(db: Session, job_id: str, actor_id: str) -> str:
    """Close a proven failed installer, never replay it or erase its history.

    SQLite/local-storage only, like the worker. Exclude dispatch/reconciliation
    with the worker lock, then fence confirmation and enrollment with the shared
    SQLite writer reservation before reading any decision-making state.
    No client-supplied assertion can substitute for persisted wrapper evidence.
    """
    from datetime import UTC, datetime

    from sqlalchemy.engine import Engine

    from ..models import BootstrapToken
    from ..provisioning.worker import worker_lock
    from .enrollment import normalize_hostname

    bind = db.get_bind()
    database = str(bind.url if isinstance(bind, Engine) else bind.engine.url)
    with worker_lock(database) as acquired:
        if not acquired:
            raise ValueError("INSTALLER_OR_WORKER_ACTIVE")
        db.execute(
            update(ProvisioningOwnership)
            .where(false())
            .values(generation=ProvisioningOwnership.generation)
        )
        db.expire_all()
        job = db.get(ProvisioningJob, job_id)
        if job is None or job.requester_id != actor_id:
            raise ValueError("JOB_NOT_FOUND")
        previous = db.scalar(
            select(ProvisioningEvent).where(
                ProvisioningEvent.job_id == job.id,
                ProvisioningEvent.code == "RECONCILED_NO_ENROLLMENT",
            )
        )
        if previous is not None:
            # Idempotent even after ownership has moved to a replacement job.
            db.commit()
            return job.target_id
        plan = json.loads(job.plan_json)
        token = (
            db.get(BootstrapToken, plan.get("bootstrap_token_id"))
            if plan.get("bootstrap_token_id")
            else None
        )
        owner = db.get(ProvisioningOwnership, job.target_id)
        target = db.get(ProvisioningTarget, job.target_id)
        hostname = normalize_hostname(plan.get("hostname", ""))
        if (
            job.operation != "INSTALL"
            or job.step != "INSTALL_ADMITTED"
            or job.state not in ("VERIFYING", "FAILED")
            or not job.reconciliation_required
            or job.cancel_requested_at is not None
            or job.expected_host_id is not None
            or not hostname
            or token is None
            or token.hostname != hostname
            or token.consumed_at is not None
            or token.consumed_by is not None
            or owner is None
            or owner.owner_job_id != job.id
            or owner.generation != plan.get("ownership_generation")
            or owner.disposition != "HELD"
            or owner.host_id is not None
            or target is None
            or target.host_id is not None
            or db.scalar(select(Host.id).where(Host.hostname == hostname)) is not None
        ):
            raise ValueError("UNSAFE_RECONCILIATION")
        outcome = _proven_installer_failure(db, job, plan)
        if outcome is None:
            raise ValueError("INSTALLER_EXIT_NOT_PROVEN")
        stamp = now_ms()
        token.revoked_at = token.revoked_at or datetime.now(UTC)
        if not release_for_retry(db, job.target_id, job.id, owner.generation):
            raise ValueError("OWNERSHIP_CHANGED")
        job.state = "FAILED"
        job.reason_code = "RECONCILED_NO_ENROLLMENT"
        job.reconciliation_required = False
        job.dispatch_blocked = True
        job.completed_at = job.completed_at or stamp
        job.updated_at = stamp
        sequence = (
            db.scalar(
                select(func.max(ProvisioningEvent.sequence)).where(
                    ProvisioningEvent.job_id == job.id
                )
            )
            or 0
        ) + 1
        db.add(
            ProvisioningEvent(
                job_id=job.id,
                sequence=sequence,
                at=stamp,
                actor_kind="OPERATOR",
                actor_id=actor_id,
                code="RECONCILED_NO_ENROLLMENT",
                state="FAILED",
                step=job.step,
                safe_detail_json=json.dumps(
                    {
                        "evidence_sequence": outcome.sequence,
                        "ownership_generation": owner.generation,
                    }
                ),
            )
        )
        db.commit()
        return job.target_id
