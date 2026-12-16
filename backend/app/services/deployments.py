"""Deployment domain logic: templates, operations, command claim/delivery.

Semantics pinned here (single source of truth):
- One deployment per (host, template): redeploy reuses it (idempotent).
- One in-flight (QUEUED/RUNNING) operation per deployment: a deploy request
  while one is in flight returns the SAME operation (deduplicated=true).
- SUCCEEDED requires agent-reported verifiable evidence (result payload);
  the backend never fabricates success.
- Commands are claimed exactly once (atomic status flip QUEUED->RUNNING).
- Results are first-write-wins; duplicate deliveries are acknowledged as
  accepted=false (idempotent), never re-executed.
- Terminal ops (SUCCEEDED/FAILED/UNKNOWN) are not re-claimed on poll.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from types import MappingProxyType

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.codes import ErrorCode
from ..core.config import get_settings
from ..core.errors import ApiError
from ..models import DeploymentOperation, DeploymentTemplate, Host, HostEvent, ManagedDeployment, OperationEvent
from ..schemas import AgentCommand, DeployRequest, OperationOut

logger = logging.getLogger("nimbusops.deployments")

IN_FLIGHT = ("QUEUED", "RUNNING")
TERMINAL = ("SUCCEEDED", "FAILED", "UNKNOWN")

OP_TYPES = ("DEPLOY", "START", "STOP", "RESTART", "REMOVE")

# Product contract: Docker Hub's linux/amd64 platform manifest, not a mutable
# tag or multi-platform index. Keep the independently packaged agent aligned.
NGINX_IMAGE = "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8"
WHOAMI_IMAGE = "traefik/whoami@sha256:80f8bb74f634d45d55967820a702c5fddf01cf92968bb29ed7a3573dd16b0e55"
CADDY_IMAGE = "caddy@sha256:fc9cbc100585871d18d4e451cca7021785c90a7006087427ae5ceb3e4efe6424"
APACHE_IMAGE = "httpd@sha256:5ddc13143f251758eb7277bdb5ec5afee3a67c5a226861ec4f12b6bcf5e62b8f"
ECHO_IMAGE = "ealen/echo-server@sha256:491b3159ed7c1cfbc23b230398f5d866f19521c83f992ca124f939438c495aa9"

# Display names stay production-like: no "Demo" in the browser catalog. The
# nginx key stays pinned because a tracked deployment still references it.
_APPROVED_TEMPLATES: dict[str, dict[str, object]] = {
    "nginx-demo": {
        "name": "Nginx Web Server",
        "description": "Deterministic single-container Nginx serving the default page.",
        "image": NGINX_IMAGE,
        "container_port": 80,
        "host_port": 18080,
        "is_approved": True,
    },
    "traefik-whoami": {
        "name": "Traefik Whoami",
        "description": "Lightweight HTTP echo service for deployment verification.",
        "image": WHOAMI_IMAGE,
        "container_port": 80,
        "host_port": 18081,
        "is_approved": True,
    },
    "caddy-web": {
        "name": "Caddy Web Server",
        "description": "Caddy serving the default site over HTTP.",
        "image": CADDY_IMAGE,
        "container_port": 80,
        "host_port": 18082,
        "is_approved": True,
    },
    "apache-httpd": {
        "name": "Apache HTTP Server",
        "description": "Apache HTTP Server serving the default site.",
        "image": APACHE_IMAGE,
        "container_port": 80,
        "host_port": 18083,
        "is_approved": True,
    },
    "http-echo": {
        "name": "HTTP Echo Service",
        "description": "HTTP echo endpoint for request inspection.",
        "image": ECHO_IMAGE,
        "container_port": 80,
        "host_port": 18084,
        "is_approved": True,
    },
}

# The runtime allowlist is read-only, including each template's image pin.
APPROVED_TEMPLATES: Mapping[str, Mapping[str, object]] = MappingProxyType({
    key: MappingProxyType(definition) for key, definition in _APPROVED_TEMPLATES.items()
})
del _APPROVED_TEMPLATES

# Exact key -> image pin allowlist; the deploy gate reads this frozen mapping.
APPROVED_IMAGES: Mapping[str, object] = MappingProxyType({
    key: definition["image"] for key, definition in APPROVED_TEMPLATES.items()
})

# Legacy catalog keys that must be renamed on startup. Deployment rows are
# repointed first; container names and operation history are left untouched.
LEGACY_TEMPLATE_KEYS = {"whoami-demo": "traefik-whoami"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def reconcile_timed_out_ops(db: Session | None = None, now: datetime | None = None) -> int:
    """Re-queue RUNNING ops whose claim deadline (`timeout_at`) has passed.

    Threat I4: an agent that claims a command and dies would otherwise wedge
    the operation in RUNNING forever (blocking its deployment). The reconciler
    releases the claim (status back to QUEUED, claim window cleared) so the
    next poll re-delivers. Terminal ops are never touched; the sweep is
    idempotent (a second run finds nothing).

    Returns the number of re-queued operations. `now` is injectable for tests;
    `db` defaults to a fresh session so the lifespan background task and the
    pre-poll lazy call share one code path.
    """
    if db is None:
        from ..core.db import session_scope

        with session_scope() as owned:
            return reconcile_timed_out_ops(owned, now)
    now = now or _utcnow()
    stale_ids = db.scalars(
        select(DeploymentOperation.id).where(
            DeploymentOperation.status == "RUNNING",
            DeploymentOperation.timeout_at.is_not(None),
            DeploymentOperation.timeout_at < now,
        )
    ).all()
    if not stale_ids:
        return 0
    # Per-op conditional update: only ops this pass actually transitioned
    # get a REQUEUED event — a race winner (result submitted meanwhile)
    # must not gain a false requeue event.
    requeued = 0
    for op_id in stale_ids:
        result = db.execute(
            update(DeploymentOperation)
            .where(
                DeploymentOperation.id == op_id,
                DeploymentOperation.status == "RUNNING",
                DeploymentOperation.timeout_at.is_not(None),
                DeploymentOperation.timeout_at < now,
            )
            .values(status="QUEUED", claimed_at=None, timeout_at=None, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 1:
            requeued += 1
            db.add(OperationEvent(operation_id=op_id, event="REQUEUED_TIMEOUT", detail="claim timeout exceeded"))
    db.commit()
    if requeued:
        logger.warning("recovery: re-queued %d timed-out operation(s)", requeued)
    return requeued


def _get_host_or_404(db: Session, host_id: str) -> Host:
    host = db.get(Host, host_id)
    if host is None:
        raise ApiError(404, ErrorCode.HOST_NOT_FOUND, f"host {host_id} not found")
    return host


def _get_deployment_or_404(db: Session, deployment_id: str) -> ManagedDeployment:
    dep = db.get(ManagedDeployment, deployment_id)
    if dep is None:
        raise ApiError(404, ErrorCode.DEPLOYMENT_NOT_FOUND, f"deployment {deployment_id} not found")
    return dep


# ----------------------------------------------------------------- templates


def seed_templates(db: Session) -> None:
    """Idempotently seed and upgrade the approved template catalog."""
    for old_key, new_key in LEGACY_TEMPLATE_KEYS.items():
        legacy = db.get(DeploymentTemplate, old_key)
        if legacy is None:
            continue
        target = db.get(DeploymentTemplate, new_key)
        if target is None:
            target = DeploymentTemplate(key=new_key, **APPROVED_TEMPLATES[new_key])
            db.add(target)
            db.flush()
        # A host may already track the target key. Never collapse two tracked
        # deployments into one: repoint only the non-conflicting rows.
        conflict_hosts = {
            host_id
            for host_id, in db.execute(
                select(ManagedDeployment.host_id).where(ManagedDeployment.template_key == new_key)
            )
        }
        repoint = update(ManagedDeployment).where(ManagedDeployment.template_key == old_key)
        if conflict_hosts:
            repoint = repoint.where(ManagedDeployment.host_id.notin_(conflict_hosts))
        db.execute(repoint.values(template_key=new_key))
        leftover = db.scalar(
            select(ManagedDeployment.id)
            .where(ManagedDeployment.template_key == old_key)
            .limit(1)
        )
        if leftover is None:
            db.delete(legacy)
        else:
            # Keep the FK target for the legacy row, but hide it from the
            # browser catalog. Data preservation beats a cosmetic key rename.
            legacy.is_approved = False
        db.flush()

    for key, definition in APPROVED_TEMPLATES.items():
        existing = db.get(DeploymentTemplate, key)
        if existing is None:
            db.add(DeploymentTemplate(key=key, **definition))
        else:
            # Upgrade catalog metadata only: an operator's disapproval and
            # tracked container names/history stay intact across restarts.
            for field, value in definition.items():
                if field != "is_approved":
                    setattr(existing, field, value)
    db.commit()


def list_templates(db: Session) -> list[DeploymentTemplate]:
    return list(
        db.scalars(
            select(DeploymentTemplate)
            .where(DeploymentTemplate.is_approved)
            .where(DeploymentTemplate.key.in_(APPROVED_TEMPLATES))
            .order_by(DeploymentTemplate.key)
        ).all()
    )


def _get_template_or_422(db: Session, key: str) -> DeploymentTemplate:
    tmpl = db.get(DeploymentTemplate, key)
    approved_image = APPROVED_IMAGES.get(key)
    if (
        tmpl is None
        or approved_image is None
        or not tmpl.is_approved
        or tmpl.key != key
        or tmpl.image != approved_image
    ):
        raise ApiError(422, ErrorCode.INVALID_TEMPLATE, f"template {key!r} is not an approved template")
    return tmpl


# ------------------------------------------------------------- deployments


def probe_url_for(tmpl: DeploymentTemplate) -> str:
    """Per-deployment URL the dashboard links and probes.

    Always built from the template's own host port
    (``http://localhost:<host_port>/``). The agent-reported URL in the
    operation result is evidence, not an address: the agent reports the
    URL it probed, which can carry the container port (e.g. 8080)
    instead of the host-mapped port, so trusting it would link the
    dashboard at the wrong port.

    A per-host override (``app_access_url``) must never be applied here:
    it is one URL per host, so it collapses every deployment on that
    host onto the same address and the dashboard shows nginx and whoami
    at the same URL.
    """
    return f"http://localhost:{tmpl.host_port}/"


def access_url_for(host: Host, tmpl: DeploymentTemplate) -> str:
    """Browser-facing app URL for this deployment on its host.

    Uses the operator-registered per-host app_access_url (scheme + host)
    with THIS template's host port, so deployments on one host stay
    distinct and the dashboard does not always link to localhost. Falls
    back to the loopback probe URL when no override is registered or the
    override fails validation (http/https, no credentials).
    """
    from urllib.parse import urlsplit

    from ..provisioning.registration import app_access_url_for
    from ..provisioning.ssh import validate_app_access_url

    override = app_access_url_for(host.hostname)
    if override:
        try:
            validate_app_access_url(override)
        except ValueError:
            override = None
    if not override:
        return probe_url_for(tmpl)
    parts = urlsplit(override)
    path = parts.path or "/"
    return f"{parts.scheme}://{parts.hostname}:{tmpl.host_port}{path}"


def _container_name(host: Host, tmpl: DeploymentTemplate) -> str:
    """Deterministic, label-verified container name (no collisions with
    unrelated containers: NimbusOps names always carry the prefix)."""
    return f"nimbusops-{tmpl.key}-{host.id[:8]}"


def _latest_op(db: Session, deployment_id: str) -> DeploymentOperation | None:
    return db.scalar(
        select(DeploymentOperation)
        .where(DeploymentOperation.deployment_id == deployment_id)
        .order_by(DeploymentOperation.created_at.desc(), DeploymentOperation.id.desc())
        .limit(1)
    )


def _op_out(op: DeploymentOperation) -> OperationOut:
    result = None
    if op.result_json:
        try:
            result = json.loads(op.result_json)
        except json.JSONDecodeError:
            result = None
    return OperationOut(
        degraded=bool(isinstance(result, dict) and result.get("degraded") is True),
        id=op.id,
        deployment_id=op.deployment_id,
        host_id=op.host_id,
        op_type=op.op_type,
        status=op.status,
        created_at=op.created_at,
        updated_at=op.updated_at,
        completed_at=op.completed_at,
        result=result,
        error_code=op.error_code,
        error_message=op.error_message,
    )


def create_deployment(db: Session, req: DeployRequest, actor: str = "operator") -> tuple[ManagedDeployment, DeploymentOperation, bool]:
    """Create (or reuse) the (host, template) deployment; return (dep, op, dedup).

    Duplicate protection is enforced by the database as well as by this
    read-then-write path: ``managed_deployments`` is unique per (host,
    template) and ``ux_ops_inflight_deployment`` allows at most one
    QUEUED/RUNNING op per deployment. A losing concurrent request therefore
    receives the winner's deployment/operation (RC2 F07) instead of a 500 or a
    duplicate operation.
    """
    host = _get_host_or_404(db, req.host_id)
    tmpl = _get_template_or_422(db, req.template_key)

    for attempt in range(2):
        try:
            dep = db.scalar(
                select(ManagedDeployment).where(
                    ManagedDeployment.host_id == host.id,
                    ManagedDeployment.template_key == tmpl.key,
                )
            )
            if dep is None:
                dep = ManagedDeployment(
                    host_id=host.id,
                    template_key=tmpl.key,
                    container_name=_container_name(host, tmpl),
                )
                db.add(dep)
                db.flush()

            inflight = _find_inflight(db, dep.id)
            if inflight is not None:
                if inflight.op_type != "DEPLOY":
                    # Dedup only within the same op type: returning e.g. a
                    # STOP as the answer to a DEPLOY would lie to the caller.
                    db.rollback()
                    raise ApiError(
                        409, ErrorCode.OPERATION_IN_FLIGHT,
                        f"a {inflight.op_type} operation is already in flight for this deployment",
                    )
                db.commit()
                return dep, inflight, True

            op = DeploymentOperation(
                deployment_id=dep.id,
                host_id=host.id,
                op_type="DEPLOY",
                status="QUEUED",
            )
            db.add(op)
            db.flush()
            db.add(
                OperationEvent(
                    operation_id=op.id, event="CREATED",
                    detail=f"template={tmpl.key} host={host.hostname} actor={actor}"[:512]
                )
            )
            db.add(HostEvent(host_id=host.id, event="OPERATION_CREATED", actor=actor[:64],
                             detail=f"op=DEPLOY deployment={dep.id} template={tmpl.key}"))
            db.commit()
            return dep, op, False
        except ApiError:
            raise
        except IntegrityError:
            # A concurrent writer won the unique constraint. Discard our
            # attempt and read the winner's state on the next pass.
            db.rollback()
            if attempt == 0:
                continue
            return _resolve_concurrent_conflict(db, host_id=host.id, template_key=tmpl.key)

    raise AssertionError("unreachable")


def _find_inflight(db: Session, deployment_id: str) -> DeploymentOperation | None:
    return db.scalar(
        select(DeploymentOperation)
        .where(
            DeploymentOperation.deployment_id == deployment_id,
            DeploymentOperation.status.in_(IN_FLIGHT),
        )
        .order_by(DeploymentOperation.created_at.desc())
        .limit(1)
    )


def _resolve_concurrent_conflict(
    db: Session, *, host_id: str, template_key: str
) -> tuple[ManagedDeployment, DeploymentOperation, bool]:
    """Return the concurrent winner's deployment/operation.

    Reached only when both attempts lost a unique-constraint race, which means
    another request did commit; never invent a new operation here.
    """
    dep = db.scalar(
        select(ManagedDeployment).where(
            ManagedDeployment.host_id == host_id,
            ManagedDeployment.template_key == template_key,
        )
    )
    if dep is None:
        raise ApiError(409, ErrorCode.INTERNAL, "concurrent deployment creation failed; retry")
    op = _find_inflight(db, dep.id)
    if op is None:
        op = db.scalar(
            select(DeploymentOperation)
            .where(DeploymentOperation.deployment_id == dep.id)
            .order_by(DeploymentOperation.created_at.desc(), DeploymentOperation.id.desc())
            .limit(1)
        )
    if op is None:
        raise ApiError(409, ErrorCode.INTERNAL, "concurrent operation creation failed; retry")
    return dep, op, True


def create_lifecycle_operation(db: Session, deployment_id: str, op_type: str, actor: str = "operator") -> tuple[ManagedDeployment, DeploymentOperation, bool]:
    """Queue START, STOP, RESTART, or REMOVE for an existing deployment (same dedup rules).

    F2: REMOVE (undeploy) follows the lifecycle pattern exactly — dedup
    in-flight, first-write-wins result, claim timeout reconciliation. The
    ManagedDeployment row is deleted only in submit_result, and only when the
    agent reports a SUCCEEDED REMOVE; FAILED/UNKNOWN keep the row.
    """
    if op_type not in ("START", "STOP", "RESTART", "REMOVE"):
        raise ApiError(422, ErrorCode.INVALID_OPERATION, f"op_type {op_type!r} not permitted")
    dep = _get_deployment_or_404(db, deployment_id)

    for attempt in range(2):
        try:
            inflight = _find_inflight(db, dep.id)
            if inflight is not None:
                if inflight.op_type != op_type:
                    db.rollback()
                    raise ApiError(
                        409, ErrorCode.OPERATION_IN_FLIGHT,
                        f"a {inflight.op_type} operation is already in flight for this deployment",
                    )
                db.commit()
                return dep, inflight, True

            op = DeploymentOperation(
                deployment_id=dep.id,
                host_id=dep.host_id,
                op_type=op_type,
                status="QUEUED",
            )
            db.add(op)
            db.flush()
            db.add(OperationEvent(operation_id=op.id, event="CREATED",
                                  detail=f"deployment={dep.id} actor={actor}"[:512]))
            db.add(HostEvent(host_id=dep.host_id, event="OPERATION_CREATED", actor=actor[:64],
                             detail=f"op={op_type} deployment={dep.id}"))
            db.commit()
            return dep, op, False
        except ApiError:
            raise
        except IntegrityError:
            db.rollback()
            if attempt == 0:
                continue
            winner = _find_inflight(db, dep.id)
            if winner is not None:
                return dep, winner, True
            raise ApiError(409, ErrorCode.INTERNAL, "concurrent operation creation failed; retry")

    raise AssertionError("unreachable")


# --------------------------------------------------------- agent command API


def poll_commands(db: Session, host_id: str, limit: int = 8, docker_enabled: bool = True) -> list[AgentCommand]:
    """Atomically claim QUEUED ops for this host: QUEUED -> RUNNING.

    A claimed op is delivered exactly once (claim is part of delivery);
    disconnected agents pick work up on their next poll. Terminal ops are
    never re-delivered.

    Phase 3B: the reconciler runs first, so an op whose agent died mid-run
    (past `timeout_at`) is back in QUEUED and claimable again. When
    `docker_enabled` is False, DEPLOY ops are NOT claimed (§5.3): they remain
    QUEUED until an operator enables Docker.
    """
    now = _utcnow()
    host = db.get(Host, host_id)
    if host is not None and (bool(host.is_revoked) or host.enrollment_status == "REVOKED"):
        raise ApiError(401, ErrorCode.HOST_REVOKED, "agent credential revoked")
    reconcile_timed_out_ops(db, now)
    if not docker_enabled:
        # RC2 F04: every operation type here mutates a Docker resource. A
        # disabled host claims nothing; queued work stays QUEUED (not lost)
        # until an operator re-enables Docker. In-flight RUNNING work is not
        # forcibly terminated — the agent applies the same check before acting.
        return []
    claim_query = (
        select(DeploymentOperation.id)
        .where(DeploymentOperation.host_id == host_id, DeploymentOperation.status == "QUEUED")
        .order_by(DeploymentOperation.created_at.asc())
        .limit(limit)
    )
    queued_ids = db.scalars(claim_query).all()
    claimed: list[AgentCommand] = []
    for op_id in queued_ids:
        # Atomic claim: UPDATE ... WHERE status='QUEUED' guards against
        # double-delivery across concurrent pollers.
        updated = db.execute(
            update(DeploymentOperation)
            .where(DeploymentOperation.id == op_id, DeploymentOperation.status == "QUEUED")
            .values(
                status="RUNNING",
                claimed_at=now,
                updated_at=now,
                timeout_at=now + timedelta(seconds=get_settings().op_claim_timeout_seconds),
                claim_generation=DeploymentOperation.claim_generation + 1,
            )
            .execution_options(synchronize_session=False)
        )
        if updated.rowcount == 1:
            db.add(OperationEvent(operation_id=op_id, event="CLAIMED", detail=f"host={host_id}"))
            op = db.get(DeploymentOperation, op_id)
            cmd = AgentCommand(**_op_out(op).model_dump())
            cmd.claim_generation = op.claim_generation
            # Template payload rides on EVERY op type: the agent needs
            # container_name to act (DEPLOY runs it; START/STOP address it).
            # Phase 2 attached it only for DEPLOY, so real START/STOP failed
            # with UNAPPROVED_OPERATION ("container name '' outside managed
            # prefix") — caught in Stage B live validation.
            dep = db.get(ManagedDeployment, op.deployment_id)
            tmpl = db.get(DeploymentTemplate, dep.template_key)
            cmd.template = {
                "key": tmpl.key,
                "image": tmpl.image,
                "container_port": tmpl.container_port,
                "host_port": tmpl.host_port,
                "container_name": dep.container_name,
            }
            claimed.append(cmd)
    db.commit()
    return claimed


def submit_result(
    db: Session, host_id: str, operation_id: str, req  # CommandResultRequest
) -> tuple[DeploymentOperation, bool]:
    """Record the agent's result with a conditional (CAS) terminal transition.

    Exactly one submission wins. A duplicate delivery, a result from an older
    claim generation, or a result that arrives after another writer already
    terminated the operation is acknowledged with accepted=False and never
    overwrites the recorded evidence (RC2 F07).
    """
    op = db.get(DeploymentOperation, operation_id)
    if op is None:
        raise ApiError(404, ErrorCode.OPERATION_NOT_FOUND, f"operation {operation_id} not found")
    if op.host_id != host_id:
        raise ApiError(403, ErrorCode.FORBIDDEN_HOST, "operation belongs to another host")
    if op.status in TERMINAL:
        # Idempotent redelivery: keep original evidence.
        return op, False

    now = _utcnow()
    values: dict = {
        "status": req.status,
        "completed_at": now,
        "updated_at": now,
        "error_code": req.error_code,
        "error_message": (req.error_message or "")[:512] or None,
    }
    if req.result is not None:
        serialized = json.dumps(req.result)
        # Never store a character-truncated (invalid) JSON document.
        values["result_json"] = (
            serialized if len(serialized) <= 2048 else json.dumps({"_truncated": True})
        )

    requested_generation = getattr(req, "claim_generation", None)
    if requested_generation is None:
        raise ApiError(422, ErrorCode.INVALID_OPERATION,
                       "claim_generation is required to submit a result")
    # Results are accepted only from RUNNING (claimed) operations: a QUEUED
    # op was never delivered, so a result for it is stale or forged.
    conditions = [
        DeploymentOperation.id == operation_id,
        DeploymentOperation.host_id == host_id,
        DeploymentOperation.status == "RUNNING",
        DeploymentOperation.claim_generation == requested_generation,
    ]

    updated = db.execute(
        update(DeploymentOperation)
        .where(*conditions)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    if updated.rowcount != 1:
        # Lost the race, stale generation, or already terminal: do not write.
        db.rollback()
        current = db.get(DeploymentOperation, operation_id)
        return current, False

    # Snapshot the acknowledged terminal state BEFORE any retirement delete:
    # a successful REMOVE cascades the operation rows away with the deployment,
    # so the response must be built from this detached copy, not a post-commit
    # re-read (which would be None).
    acknowledged = DeploymentOperation(
        id=op.id,
        deployment_id=op.deployment_id,
        host_id=op.host_id,
        op_type=op.op_type,
        status=req.status,
        claimed_at=op.claimed_at,
        completed_at=now,
        created_at=op.created_at,
        updated_at=now,
        claim_generation=op.claim_generation,
        result_json=values.get("result_json"),
        error_code=req.error_code,
        error_message=(req.error_message or "")[:512] or None,
    )
    db.add(OperationEvent(operation_id=operation_id, event="RESULT", detail=f"status={req.status}"))
    if (
        op.op_type == "REMOVE"
        and req.status == "SUCCEEDED"
    ):
        # F2: a proven-successful REMOVE (agent-verified absence) retires the
        # deployment row. The deployment's operation rows cascade with it (the
        # pre-existing delete semantics for managed_deployments), so the
        # durable audit trail is written to the append-only host_events table
        # instead: it has no FK and survives the deployment. FAILED/UNKNOWN
        # keep the row: the container state was not proven removed.
        dep = db.get(ManagedDeployment, op.deployment_id)
        if dep is not None:
            db.delete(dep)
            db.add(
                HostEvent(
                    host_id=op.host_id,
                    event="DEPLOYMENT_REMOVED",
                    actor="agent",
                    detail=(
                        f"REMOVE succeeded: deployment={op.deployment_id} "
                        f"template={dep.template_key} container={dep.container_name} "
                        "retired from the fleet"
                    )[:512],
                )
            )
    db.commit()
    db.expire_all()
    return acknowledged, True


def get_operation(db: Session, operation_id: str) -> DeploymentOperation:
    op = db.get(DeploymentOperation, operation_id)
    if op is None:
        raise ApiError(404, ErrorCode.OPERATION_NOT_FOUND, f"operation {operation_id} not found")
    return op


# ------------------------------------------------------------- app inventory


def _reported_state(
    op: DeploymentOperation | None,
) -> tuple[str | None, bool | None, int | None, datetime | None, str | None, bool]:
    """Extract agent-reported container state from the most recent op with evidence."""
    if op is None or not op.result_json:
        return None, None, None, None, None, False
    try:
        result = json.loads(op.result_json)
    except json.JSONDecodeError:
        return None, None, None, None, None, False
    state = result.get("container_state")
    http_ok = result.get("http_ok")
    raw_status = result.get("http_status")
    app_url = result.get("app_url")
    if not isinstance(state, str):
        state = None
    elif state.upper() not in ("CREATED", "RUNNING", "PAUSED", "EXITED", "DEAD"):
        # Unknown agent-reported state is reported honestly as UNKNOWN,
        # never passed through to a response schema that would 500.
        state = "UNKNOWN"
    else:
        state = state.upper()
    if not isinstance(http_ok, bool):
        http_ok = None
    if type(raw_status) is not int or not 100 <= raw_status <= 599:
        raw_status = None
    if not isinstance(app_url, str):
        app_url = None
    degraded = result.get("degraded") is True
    return state, http_ok, raw_status, op.completed_at or op.updated_at, app_url, degraded


def _latest_ops_map(db: Session, deployment_ids: list[str]) -> dict[str, DeploymentOperation]:
    """Latest operation per deployment in ONE query (no N+1)."""
    if not deployment_ids:
        return {}
    from sqlalchemy import func as _func

    ranked = (
        select(
            DeploymentOperation.id.label("oid"),
            _func.row_number()
            .over(
                partition_by=DeploymentOperation.deployment_id,
                order_by=(DeploymentOperation.created_at.desc(), DeploymentOperation.id.desc()),
            )
            .label("rn"),
        )
        .where(DeploymentOperation.deployment_id.in_(deployment_ids))
        .subquery()
    )
    rows = db.scalars(
        select(DeploymentOperation)
        .join(ranked, DeploymentOperation.id == ranked.c.oid)
        .where(ranked.c.rn == 1)
    ).all()
    return {row.deployment_id: row for row in rows}


def list_managed_apps(db: Session, limit: int = 100, offset: int = 0) -> tuple[list[dict], int]:
    """Managed application inventory with honest unknown-when-unreported state."""
    from sqlalchemy import func as _func

    total = int(db.scalar(select(_func.count()).select_from(ManagedDeployment)) or 0)
    rows = db.execute(
        select(ManagedDeployment, Host, DeploymentTemplate)
        .join(Host, ManagedDeployment.host_id == Host.id)
        .join(DeploymentTemplate, ManagedDeployment.template_key == DeploymentTemplate.key)
        .order_by(ManagedDeployment.created_at.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    latest = _latest_ops_map(db, [dep.id for dep, _h, _t in rows])
    apps = []
    for dep, host, tmpl in rows:
        last_op = latest.get(dep.id)
        state, http_ok, http_status, reported_at, _reported_url, degraded = _reported_state(last_op)
        probe_url = probe_url_for(tmpl)
        apps.append(
            {
                "deployment_id": dep.id,
                "host_id": host.id,
                "hostname": host.hostname,
                "template_key": dep.template_key,
                "container_name": dep.container_name,
                "app_url": access_url_for(host, tmpl),
                "probe_url": probe_url,
                "last_operation": _op_out(last_op) if last_op else None,
                "container_state": state,
                "http_ok": http_ok,
                "http_status": http_status,
                "reported_at": reported_at,
                "degraded": degraded,
            }
        )
    return apps, total


def get_container_state(db: Session, deployment_id: str) -> dict:
    """Actual container state as last reported by the agent (never fabricated)."""
    dep = _get_deployment_or_404(db, deployment_id)
    tmpl = db.get(DeploymentTemplate, dep.template_key)
    host = db.get(Host, dep.host_id)
    last_op = _latest_op(db, dep.id)
    state, http_ok, http_status, reported_at, _reported_url, degraded = _reported_state(last_op)
    if state is None:
        state = "NOT_REPORTED"
    probe_url = probe_url_for(tmpl) if tmpl else "http://localhost:18080/"
    app_url = access_url_for(host, tmpl) if (host is not None and tmpl is not None) else probe_url
    return {
        "deployment_id": dep.id,
        "container_state": state,
        "http_ok": http_ok,
        "http_status": http_status,
        "reported_at": reported_at,
        "degraded": degraded,
        "container_name": dep.container_name,
        "app_url": app_url,
        "probe_url": probe_url,
    }
