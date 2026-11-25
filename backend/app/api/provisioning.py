"""ADMIN-only target discovery. Server policy is the authorization boundary."""

import json
import os
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..models import Operator
from ..models.provisioning import ProvisioningEvent, ProvisioningJob
from ..provisioning.ssh import Target, load_targets, preflight, validate_app_access_url
from ..provisioning.registration import profiles, register_target
from pydantic import IPvAnyAddress
from ..services.provisioning import (
    confirm_plan,
    confirmation_hash,
    recover_confirmation,
    reconcile_admitted_failure,
    reconciliation_eligibility,
    retry_plan,
    save_plan,
)
from ..services.provisioning_cancellation import administrative_cancellation
from .operators import require_operator

router = APIRouter(prefix="/api/v1/provisioning")
admin = require_operator(role="ADMIN")


class PreflightRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: str = Field(min_length=1, max_length=255)


def configured_targets() -> dict[str, Target]:
    path = os.environ.get("NIMBUSOPS_SSH_TARGETS_FILE")
    try:
        return load_targets(Path(path)) if path else {}
    except (ValueError, OSError):
        raise HTTPException(503, "TARGET_POLICY_INVALID") from None


@router.get("/targets")
def targets(op: Annotated[Operator, Depends(admin)]) -> dict[str, Any]:
    return {
        "targets": [
            {"id": t.id, "hostname": t.hostname, "address": t.address}
            for t in configured_targets().values()
        ]
    }


@router.post("/preflight")
def inspect_target(
    req: PreflightRequest,
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    target = configured_targets().get(req.target_id)
    if target is None:
        raise HTTPException(404, "TARGET_NOT_AUTHORIZED")
    try:
        facts = preflight(target)
    except ValueError:
        raise HTTPException(409, "PREFLIGHT_REJECTED") from None
    try:
        plan = save_plan(db, op.id, target, facts)
    except ValueError:
        raise HTTPException(409, "EXISTING_IDENTITY_OR_BINDING") from None
    return {
        "target_id": target.id,
        "facts": facts,
        "validation_id": plan.id,
        "approval_hash": plan.plan_hash,
        "expires_at": plan.expires_at,
        "changes": (
            [
                "Install pinned executor agent",
                "Create dedicated service user",
                "Create and enable systemd service",
                "Install executor agent with Docker socket access",
            ]
            if target.agent_mode == "executor"
            else [
                "Install pinned telemetry-only agent",
                "Create dedicated service user",
                "Create and enable systemd service",
                "No Docker permissions",
            ]
        ),
        "installation_enabled": True,
    }


class RegisterTargetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hostname: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,252}$")
    address: IPvAnyAddress
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,252}$")
    profile_id: str = Field(min_length=1, max_length=255)
    machine_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    instance: str = Field(default="", pattern=r"^$|^[a-z0-9][a-z0-9-]{0,31}$")
    agent_mode: Literal["telemetry-only", "executor"] = "telemetry-only"
    app_access_url: str = Field(default="", max_length=512)

    @field_validator("app_access_url")
    @classmethod
    def _valid_access_url(cls, value: str) -> str:
        return validate_app_access_url(value)


@router.get("/profiles")
def ssh_profiles(op: Annotated[Operator, Depends(admin)]) -> dict[str, Any]:
    try:
        return {"profiles": [{"id": key, "authentication": "SSH key"} for key in profiles()]}
    except (ValueError, OSError):
        raise HTTPException(503, "SSH_PROFILES_INVALID") from None


@router.post("/targets", status_code=201)
def add_target(req: RegisterTargetRequest,
               op: Annotated[Operator, Depends(admin)]) -> dict[str, str]:
    metadata = req.model_dump(exclude={"profile_id"})
    metadata["address"] = str(req.address)
    try:
        target = register_target(req.profile_id, **metadata)
    except ValueError as exc:
        allowed = {"SSH_PROFILE_NOT_CONFIGURED", "TARGET_REGISTRATION_NOT_CONFIGURED",
                   "TARGET_ALREADY_REGISTERED", "TARGET_REGISTRATION_BUSY"}
        raise HTTPException(409, str(exc) if str(exc) in allowed else "TARGET_POLICY_INVALID") from None
    except OSError:
        raise HTTPException(503, "TARGET_POLICY_NOT_WRITABLE") from None
    return {"id": target.id, "hostname": target.hostname, "address": target.address}


class ConfirmRequest(PreflightRequest):
    validation_id: str = Field(min_length=1, max_length=36)
    approval_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmed: Literal[True]
    idempotency_key: str = Field(
        min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$"
    )


@router.post("/confirm", status_code=202)
def confirm(
    req: ConfirmRequest,
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    try:
        job = recover_confirmation(
            db,
            op.id,
            req.idempotency_key,
            confirmation_hash(req.target_id, req.validation_id, req.approval_hash),
        )
        if job is None:
            target = configured_targets().get(req.target_id)
            if target is None:
                raise HTTPException(404, "TARGET_NOT_AUTHORIZED")
            job = confirm_plan(
                db,
                op.id,
                target,
                req.validation_id,
                req.approval_hash,
                idempotency_key=req.idempotency_key,
            )
    except ValueError:
        db.rollback()
        raise HTTPException(409, "APPROVAL_INVALID_OR_TARGET_RESERVED") from None
    return {"id": job.id, "state": job.state}


@router.get("/requests/{idempotency_key}")
def recover(
    idempotency_key: str,
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    job = recover_confirmation(db, op.id, idempotency_key)
    if job is None:
        raise HTTPException(404, "JOB_NOT_FOUND")
    return {"id": job.id, "state": job.state}


def job_metadata(job: ProvisioningJob) -> dict[str, Any]:
    """Project the public history allowlist, never stored plans or credentials."""
    return {
        "id": job.id,
        "target_id": job.target_id,
        "method": "Automatic Setup",
        "operation": job.operation,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "state": job.state,
        "step": job.step,
        "reason_code": job.reason_code,
        "reconciliation_required": job.reconciliation_required,
    }


@router.get("/jobs")
def list_jobs(
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """Read one newest-first page of the requesting administrator's jobs."""
    owner_filter = ProvisioningJob.requester_id == op.id
    total = db.scalar(
        select(func.count()).select_from(ProvisioningJob).where(owner_filter)
    )
    jobs = db.scalars(
        select(ProvisioningJob)
        .where(owner_filter)
        .order_by(ProvisioningJob.created_at.desc(), ProvisioningJob.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return {"jobs": [job_metadata(job) for job in jobs], "total": total or 0}


@router.get("/jobs/{job_id}")
def job_status(
    job_id: str,
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    job = db.get(ProvisioningJob, job_id)
    if job is None or job.requester_id != op.id:
        raise HTTPException(404, "JOB_NOT_FOUND")
    events = db.scalars(
        select(ProvisioningEvent)
        .where(ProvisioningEvent.job_id == job.id)
        .order_by(ProvisioningEvent.sequence)
    ).all()
    return {
        **job_metadata(job),
        "retry_allowed": job.state == "FAILED"
        and not job.reconciliation_required
        and job.step == "REVALIDATE",
        "reconciliation_allowed": reconciliation_eligibility(db, job),
        "events": [
            {
                "sequence": e.sequence,
                "code": e.code,
                "at": e.at,
                "safe_detail": safe_event_detail(e),
            }
            for e in events
        ],
    }


def safe_event_detail(event: ProvisioningEvent) -> dict[str, int | str]:
    """Explicit allowlist: never expose arbitrary provider text or stored JSON."""
    if event.code not in {
        "INSTALL_COMPLETED", "INSTALL_TIMED_OUT", "INSTALL_CANCELLED",
        "INSTALL_TRANSPORT_FAILED", "INSTALL_REMOTE_FAILURE_PROVEN",
        "ADMIN_CANCELLATION_APPROVED", "ADMIN_CANCELLATION_VERIFIED",
    }:
        return {}
    try:
        detail = json.loads(event.safe_detail_json or "{}")
    except (ValueError, TypeError):
        return {}
    if not isinstance(detail, dict):
        return {}
    result: dict[str, int | str] = {}
    if event.code in {"ADMIN_CANCELLATION_APPROVED", "ADMIN_CANCELLATION_VERIFIED"}:
        if detail.get("reason") == "EXIT_RECORD_UNAVAILABLE":
            result["reason"] = "EXIT_RECORD_UNAVAILABLE"
        for key in ("ownership_generation", "approval_sequence"):
            value = detail.get(key)
            if type(value) is int and value > 0:
                result[key] = value
        receipt = detail.get("receipt_sha256")
        if event.code == "ADMIN_CANCELLATION_VERIFIED" and isinstance(receipt, str) and len(receipt) == 64 and all(c in "0123456789abcdef" for c in receipt):
            result["receipt_sha256"] = receipt
        return result
    keys = ("installer_exit_status",) if event.code == "INSTALL_REMOTE_FAILURE_PROVEN" else (
        "installer_exit_status", "transport_exit_status",
    )
    for key in keys:
        status = detail.get(key)
        # Negative transport statuses exist in legacy failure events only.
        minimum = -255 if key == "transport_exit_status" and event.code == "INSTALL_TRANSPORT_FAILED" else 0
        if type(status) is int and minimum <= status <= 255:
            result[key] = status
    return result


@router.post("/jobs/{job_id}/retry")
def retry(
    job_id: str,
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    try:
        target_id = retry_plan(db, job_id, op.id)
    except ValueError:
        raise HTTPException(409, "UNSAFE_RETRY_REQUIRES_RECONCILIATION") from None
    return {"target_id": target_id, "next": "PREFLIGHT_AND_CONFIRM_REQUIRED"}


class AdministrativeCancellationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["EXIT_RECORD_UNAVAILABLE"]


def _administrative_cancellation(job_id: str, op: Operator, db: Session, *, complete: bool) -> dict[str, str]:
    try:
        return administrative_cancellation(db, job_id, op.id, configured_targets(), complete=complete)
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        raise HTTPException(404 if code == "JOB_NOT_FOUND" else 409, code) from None


@router.post("/jobs/{job_id}/administrative-cancellation")
def approve_administrative_cancellation(
    job_id: str,
    req: AdministrativeCancellationRequest,
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    return _administrative_cancellation(job_id, op, db, complete=False)


@router.post("/jobs/{job_id}/administrative-cancellation/completion")
def complete_administrative_cancellation(
    job_id: str,
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    return _administrative_cancellation(job_id, op, db, complete=True)


@router.post("/jobs/{job_id}/reconcile")
def reconcile(
    job_id: str,
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Release only a product-proven failed, unenrolled installation."""
    try:
        target_id = reconcile_admitted_failure(db, job_id, op.id)
    except ValueError as exc:
        db.rollback()
        if str(exc) == "JOB_NOT_FOUND":
            raise HTTPException(404, "JOB_NOT_FOUND") from None
        raise HTTPException(409, "UNSAFE_RECONCILIATION") from None
    return {"target_id": target_id, "next": "PREFLIGHT_AND_CONFIRM_REQUIRED"}
