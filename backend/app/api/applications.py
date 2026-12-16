"""Applications API (browser-facing): templates, deploy, lifecycle, state.

Phase 3B: mutating application endpoints require an operator session (AC-01);
Docker-touching operations additionally require `docker_enabled=true` on the
target host (Docker default-off, contract §6). Read endpoints remain
unauthenticated (trusted-local model, Phase 3B scope).
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.codes import ErrorCode
from ..core.db import get_db
from ..core.errors import ApiError
from ..models import DeploymentTemplate, Host, OperationEvent
from ..schemas import (
    ContainerStateResponse,
    DeployRequest,
    DeployResponse,
    ManagedAppListResponse,
    OperationEventOut,
    OperationEventsResponse,
    OperationListResponse,
    OperationOut,
    TemplateListResponse,
)
from ..services import deployments as svc
from .operators import require_operator

router = APIRouter(prefix="/api/v1")


def _require_docker_enabled(db: Session, host_id: str) -> Host:
    host = db.get(Host, host_id)
    if host is None:
        raise ApiError(404, ErrorCode.HOST_NOT_FOUND, f"host {host_id} not found")
    # F3: a revoked host refuses all Docker mutations server-side (409), not
    # just in the UI. Both stored spellings count (is_revoked flag; the
    # tombstoned enrollment_status="REVOKED"), matching public.py's effective
    # revocation view. Offline hosts are deliberately NOT rejected here:
    # queueing until the agent reconnects is the documented design.
    revoked = bool(host.is_revoked) or host.enrollment_status == "REVOKED"
    if revoked:
        raise ApiError(
            409,
            ErrorCode.HOST_REVOKED,
            "host credential is revoked; re-enroll the host before any application operation",
        )
    if not host.docker_enabled:
        raise ApiError(
            403,
            ErrorCode.DOCKER_NOT_AUTHORIZED,
            "docker operations are disabled for this host; an operator must enable them",
        )
    if host.agent_mode == "telemetry-only":
        raise ApiError(
            409,
            ErrorCode.DOCKER_UNAVAILABLE,
            "agent reports telemetry-only mode; activate the executor before deploying",
        )
    return host


def _op_response(db: Session, dep, op, dedup: bool) -> DeployResponse:
    tmpl = db.get(DeploymentTemplate, dep.template_key)
    host = db.get(Host, dep.host_id)
    return DeployResponse(
        operation_id=op.id,
        deployment_id=dep.id,
        host_id=dep.host_id,
        template_key=dep.template_key,
        status=op.status,
        container_name=dep.container_name,
        app_url=svc.access_url_for(host, tmpl) if host is not None else svc.probe_url_for(tmpl),
        deduplicated=dedup,
        op_type=op.op_type,
    )


@router.api_route("/templates", methods=["GET", "HEAD"], response_model=TemplateListResponse)
def list_templates(db: Session = Depends(get_db)) -> TemplateListResponse:
    templates = svc.list_templates(db)
    items = []
    for t in templates:
        items.append(
            {
                "key": t.key,
                "name": t.name,
                "description": t.description,
                "image": t.image,
                "container_port": t.container_port,
                "host_port": t.host_port,
                "is_approved": t.is_approved,
            }
        )
    return TemplateListResponse(templates=items)


@router.api_route("/applications", methods=["GET", "HEAD"], response_model=ManagedAppListResponse)
def list_applications(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ManagedAppListResponse:
    apps, total = svc.list_managed_apps(db, limit=limit, offset=offset)
    return ManagedAppListResponse(applications=apps, count=len(apps), total=total)


@router.post("/applications/deploy", response_model=DeployResponse, status_code=202)
def deploy(
    req: DeployRequest,
    op: object = Depends(require_operator(role="ADMIN")),
    db: Session = Depends(get_db),
) -> DeployResponse:
    _require_docker_enabled(db, req.host_id)
    dep, op_row, dedup = svc.create_deployment(db, req, actor=op.username)
    return _op_response(db, dep, op_row, dedup)


@router.post("/applications/{deployment_id}/start", response_model=DeployResponse, status_code=202)
def start_app(
    deployment_id: str,
    op: object = Depends(require_operator(role="ADMIN")),
    db: Session = Depends(get_db),
) -> DeployResponse:
    dep = svc._get_deployment_or_404(db, deployment_id)
    _require_docker_enabled(db, dep.host_id)
    dep, op_row, dedup = svc.create_lifecycle_operation(db, deployment_id, "START", actor=op.username)
    return _op_response(db, dep, op_row, dedup)


@router.post("/applications/{deployment_id}/stop", response_model=DeployResponse, status_code=202)
def stop_app(
    deployment_id: str,
    op: object = Depends(require_operator(role="ADMIN")),
    db: Session = Depends(get_db),
) -> DeployResponse:
    dep = svc._get_deployment_or_404(db, deployment_id)
    _require_docker_enabled(db, dep.host_id)
    dep, op_row, dedup = svc.create_lifecycle_operation(db, deployment_id, "STOP", actor=op.username)
    return _op_response(db, dep, op_row, dedup)


@router.post("/applications/{deployment_id}/restart", response_model=DeployResponse, status_code=202)
def restart_app(
    deployment_id: str,
    op: object = Depends(require_operator(role="ADMIN")),
    db: Session = Depends(get_db),
) -> DeployResponse:
    """Phase 5: queue a RESTART for the deployment's managed container."""
    dep = svc._get_deployment_or_404(db, deployment_id)
    _require_docker_enabled(db, dep.host_id)
    dep, op_row, dedup = svc.create_lifecycle_operation(db, deployment_id, "RESTART", actor=op.username)
    return _op_response(db, dep, op_row, dedup)


@router.post("/applications/{deployment_id}/remove", response_model=DeployResponse, status_code=202)
def remove_app(
    deployment_id: str,
    op: object = Depends(require_operator(role="ADMIN")),
    db: Session = Depends(get_db),
) -> DeployResponse:
    """F2: queue a REMOVE (undeploy) for the deployment's managed container.

    Same gates as the other lifecycle ops: ADMIN session and
    docker_enabled=true on the target host. The agent only ever touches a
    container labeled nimbusops.managed=true with a matching
    nimbusops.deployment id; on a SUCCEEDED result the deployment row is
    retired server-side. FAILED/UNKNOWN keep the row.
    """
    dep = svc._get_deployment_or_404(db, deployment_id)
    _require_docker_enabled(db, dep.host_id)
    dep, op_row, dedup = svc.create_lifecycle_operation(db, deployment_id, "REMOVE", actor=op.username)
    return _op_response(db, dep, op_row, dedup)


@router.api_route("/applications/{deployment_id}/container-state", methods=["GET", "HEAD"], response_model=ContainerStateResponse)
def container_state(deployment_id: str, db: Session = Depends(get_db)) -> ContainerStateResponse:
    return ContainerStateResponse(**svc.get_container_state(db, deployment_id))


@router.api_route("/operations/{operation_id}", methods=["GET", "HEAD"], response_model=OperationOut)
def read_operation(operation_id: str, db: Session = Depends(get_db)) -> OperationOut:
    return svc._op_out(svc.get_operation(db, operation_id))


# ------------------------------------------------- Phase 5 (FR-08): history


@router.api_route("/operations", methods=["GET", "HEAD"], response_model=OperationListResponse)
def list_operations(
    host_id: str | None = Query(default=None, max_length=36),
    status: str | None = Query(default=None, max_length=16),
    deployment_id: str | None = Query(default=None, max_length=36),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> OperationListResponse:
    """Operation history: filtered, bounded, newest-first with offset paging.

    RC2 F10: reading a bounded window from the oldest row made every recent
    operation invisible. The window now starts at the newest row and `total`
    (pre-window) tells the client how much history exists beyond it.
    """
    from sqlalchemy import func

    from ..models import DeploymentOperation

    filters = []
    if host_id is not None:
        filters.append(DeploymentOperation.host_id == host_id)
    if deployment_id is not None:
        filters.append(DeploymentOperation.deployment_id == deployment_id)
    if status is not None:
        if status not in ("QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "UNKNOWN"):
            raise ApiError(422, ErrorCode.INVALID_OPERATION, f"unknown status {status!r}")
        filters.append(DeploymentOperation.status == status)

    total = int(
        db.scalar(select(func.count()).select_from(DeploymentOperation).where(*filters)) or 0
    )
    stmt = (
        select(DeploymentOperation)
        .where(*filters)
        .order_by(
            DeploymentOperation.created_at.desc(),
            DeploymentOperation.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    )
    rows = db.scalars(stmt).all()
    items = [svc._op_out(r) for r in rows]
    return OperationListResponse(operations=items, count=len(items), total=total, offset=offset)


@router.api_route("/operations/{operation_id}/events", methods=["GET", "HEAD"], response_model=OperationEventsResponse)
def read_operation_events(
    operation_id: str,
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> OperationEventsResponse:
    """Append-only event log for one operation (id ASC = causal order)."""
    svc.get_operation(db, operation_id)  # 404 when unknown
    rows = db.scalars(
        select(OperationEvent)
        .where(OperationEvent.operation_id == operation_id)
        .order_by(OperationEvent.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return OperationEventsResponse(
        operation_id=operation_id,
        events=[
            OperationEventOut(id=e.id, at=e.at, event=e.event, detail=e.detail)
            for e in rows
        ],
    )
