"""ADMIN-only target discovery. Server policy is the authorization boundary."""

import json
import os
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..models import Host, Operator
from ..models.provisioning import (
    ProvisioningEvent, ProvisioningJob, ProvisioningOwnership, ProvisioningTarget,
)
from ..provisioning.ssh import (
    AGENT_RELEASE, AGENT_SHA256, Target, load_targets, preflight,
    validate_app_access_url, validate_target_ca_bundle,
)
from ..provisioning.registration import (
    host_key_fingerprint, profiles, register_target, unregister_target,
)
from ..provisioning.runner import pin_status
from ..provisioning.transport import prepare_transport
from ..services.provisioning import (
    approval_ttl_ms,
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
    return setup_plan_payload(target, facts, plan)


def setup_plan_payload(target: Target, facts: dict[str, str], plan: Any) -> dict[str, Any]:
    """Shape shared by explicit preflight and auto-preflight readiness."""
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
    ca_bundle: str | None = Field(default=None, max_length=512)

    @field_validator("app_access_url")
    @classmethod
    def _valid_access_url(cls, value: str) -> str:
        return validate_app_access_url(value)

    @field_validator("ca_bundle")
    @classmethod
    def _valid_ca_bundle(cls, value: str | None) -> str | None:
        # Single grammar shared with Target and the target-side installer.
        return validate_target_ca_bundle(value)


@router.get("/profiles")
def ssh_profiles(op: Annotated[Operator, Depends(admin)]) -> dict[str, Any]:
    try:
        return {"profiles": [{"id": key, "authentication": "SSH key"} for key in profiles()]}
    except (ValueError, OSError):
        raise HTTPException(503, "SSH_PROFILES_INVALID") from None


@router.get("/setup-contract")
def setup_contract(op: Annotated[Operator, Depends(admin)]) -> dict[str, Any]:
    """Read-only facts a self-service ADMIN needs before registering a target.

    Contains no credentials, key paths, or private material. The provisioning
    origin is the URL the *target* must be able to reach; `localhost` there
    means the target itself, not the browser or the controller.
    """
    return {
        "provisioning_origin": os.environ.get("NIMBUSOPS_PROVISIONING_ORIGIN", ""),
        "agent_artifact": AGENT_RELEASE,
        "agent_sha256": AGENT_SHA256,
        # F4: the approval window an operator can actually rely on when
        # reviewing facts before confirming (env-configurable, default 30 min).
        "approval_ttl_ms": approval_ttl_ms(),
        "ssh": {
            "authentication": "SSH key",
            "host_key_verification": "pinned in controller known_hosts (StrictHostKeyChecking=yes)",
            "password_auth": False,
            "keyboard_interactive": False,
            "agent_forwarding": False,
        },
        "target_prerequisites": [
            "Ubuntu 24.04, Debian 12 or Debian 13 amd64 with systemd and a 32-hex machine-id",
            "Dedicated SSH user, key installed by the operator, host key pinned in known_hosts",
            "Non-interactive sudo for the pinned installer; never a broad passwordless grant added by the product",
            "Provisioning origin reachable from the target over HTTPS with a trusted CA",
            "Unique installation instance when an existing NimbusOps agent must be preserved",
        ],
        "docker": {
            "default_enabled": False,
            "note": "Executor installation does not authorize Docker; enable it on the host page after enrollment.",
        },
    }


@router.get("/profiles/{profile_id}/host-key")
def profile_host_key(
    op: Annotated[Operator, Depends(admin)],
    profile_id: str,
    address: IPvAnyAddress,
    port: int = Query(default=22, ge=1, le=65535),
) -> dict[str, Any]:
    """Show only the fingerprint of an already pinned host key."""
    try:
        configured = profiles()
    except (ValueError, OSError):
        raise HTTPException(503, "SSH_PROFILES_INVALID") from None
    profile = configured.get(profile_id)
    if profile is None:
        raise HTTPException(404, "SSH_PROFILE_NOT_CONFIGURED")
    found = host_key_fingerprint(profile["known_hosts"], str(address), port)
    if found is None:
        raise HTTPException(404, "HOST_KEY_NOT_PINNED")
    return found


# Ephemeral, per-process results of transport/preflight prep run at registration.
# Bounded so a long-lived backend cannot accumulate arbitrary target ids.
_REGISTRATION_READINESS: dict[str, dict[str, Any]] = {}
_READINESS_LIMIT = 64


def _remember_readiness(target_id: str, value: dict[str, Any]) -> None:
    if target_id not in _REGISTRATION_READINESS and len(_REGISTRATION_READINESS) >= _READINESS_LIMIT:
        _REGISTRATION_READINESS.pop(next(iter(_REGISTRATION_READINESS)))
    _REGISTRATION_READINESS[target_id] = value


def _run_registration_readiness(
    db: Session, op: Operator, target: Target, profile_id: str
) -> dict[str, Any]:
    """Best-effort zero-touch prep; every step is reported, none is assumed."""
    readiness: dict[str, Any] = {}
    try:
        profile = profiles().get(profile_id) or {}
        start = os.environ.get("NIMBUSOPS_TUNNELS_ENABLED") == "1"
        readiness["transport"] = prepare_transport(target, profile, start=start)
    except Exception:  # noqa: BLE001 - registration already persisted
        readiness["transport"] = {"state": "FAILED", "code": "TRANSPORT_PREP_FAILED"}
    if os.environ.get("NIMBUSOPS_AUTO_PREFLIGHT") == "1":
        try:
            facts = preflight(target)
            plan = save_plan(db, op.id, target, facts)
            readiness["preflight"] = {"state": "READY", **setup_plan_payload(target, facts, plan)}
        except ValueError:
            db.rollback()
            readiness["preflight"] = {"state": "FAILED", "code": "PREFLIGHT_REJECTED"}
        except Exception:  # noqa: BLE001 - SSH/DB failure must not undo registration
            db.rollback()
            readiness["preflight"] = {"state": "FAILED", "code": "PREFLIGHT_UNAVAILABLE"}
    return readiness


@router.post("/targets", status_code=201)
def add_target(req: RegisterTargetRequest,
               op: Annotated[Operator, Depends(admin)],
               db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    metadata = req.model_dump(exclude={"profile_id"})
    metadata["address"] = str(req.address)
    if metadata.get("ca_bundle") is None:
        metadata.pop("ca_bundle", None)  # keep the operator profile's CA default
    try:
        target = register_target(req.profile_id, **metadata)
    except ValueError as exc:
        allowed = {"SSH_PROFILE_NOT_CONFIGURED", "TARGET_REGISTRATION_NOT_CONFIGURED",
                   "TARGET_ALREADY_REGISTERED", "TARGET_REGISTRATION_BUSY"}
        raise HTTPException(409, str(exc) if str(exc) in allowed else "TARGET_POLICY_INVALID") from None
    except OSError:
        raise HTTPException(503, "TARGET_POLICY_NOT_WRITABLE") from None
    _remember_readiness(target.id, _run_registration_readiness(db, op, target, req.profile_id))
    return {"id": target.id, "hostname": target.hostname, "address": target.address}


@router.get("/targets/{target_id}/readiness")
def target_readiness(
    target_id: str,
    op: Annotated[Operator, Depends(admin)],
) -> dict[str, Any]:
    """Transport and auto-preflight outcome for a target registered this process."""
    readiness = _REGISTRATION_READINESS.get(target_id)
    if readiness is None:
        raise HTTPException(404, "REGISTRATION_READINESS_NOT_FOUND")
    return readiness


@router.get("/targets/{target_id}/runner")
def target_runner(
    target_id: str,
    op: Annotated[Operator, Depends(admin)],
) -> dict[str, Any]:
    """Read-only hash-pin status; never writes the target-side runner."""
    target = configured_targets().get(target_id)
    if target is None:
        raise HTTPException(404, "TARGET_NOT_AUTHORIZED")
    origin = os.environ.get("NIMBUSOPS_PROVISIONING_ORIGIN", "")
    try:
        return pin_status(target, origin)
    except Exception:  # noqa: BLE001 - surface drift, never leak SSH detail
        raise HTTPException(503, "RUNNER_STATUS_UNAVAILABLE") from None


_ACTIVE_JOB_STATES = ("PENDING", "VALIDATING", "RUNNING", "VERIFYING")


def target_has_active_binding(db: Session, target_id: str, hostname: str) -> bool:
    """True when the target is attached to an enrolled host or a live workflow."""
    row = db.get(ProvisioningTarget, target_id)
    if row is not None and row.host_id:
        return True
    if db.scalar(select(ProvisioningOwnership.target_id).where(
            ProvisioningOwnership.target_id == target_id,
            ProvisioningOwnership.disposition.in_(("HELD", "RECONCILING")))):
        return True
    if db.scalar(select(ProvisioningJob.id).where(
            ProvisioningJob.target_id == target_id,
            ProvisioningJob.state.in_(_ACTIVE_JOB_STATES))):
        return True
    return db.scalar(select(Host.id).where(
        Host.hostname == hostname, Host.revoked_at.is_(None))) is not None


@router.delete("/targets/{target_id}")
def delete_target(
    target_id: str,
    op: Annotated[Operator, Depends(admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Remove a mistaken authorization without touching enrolled servers."""
    target = configured_targets().get(target_id)
    if target is None:
        raise HTTPException(404, "TARGET_NOT_AUTHORIZED")
    if target_has_active_binding(db, target.id, target.hostname):
        raise HTTPException(409, "TARGET_BOUND_TO_ACTIVE_SERVER")
    try:
        removed = unregister_target(target_id)
    except ValueError as exc:
        code = str(exc)
        if code == "TARGET_NOT_AUTHORIZED":
            raise HTTPException(404, code) from None
        if code in {"BASELINE_TARGET_PROTECTED", "TARGET_REGISTRATION_BUSY",
                    "TARGET_REGISTRATION_NOT_CONFIGURED"}:
            raise HTTPException(409, code) from None
        raise HTTPException(503, "TARGET_POLICY_INVALID") from None
    except OSError:
        raise HTTPException(503, "TARGET_POLICY_NOT_WRITABLE") from None
    return {"id": removed.id, "hostname": removed.hostname, "address": removed.address}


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
