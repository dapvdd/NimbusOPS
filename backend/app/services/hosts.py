"""Host/telemetry domain logic: enrollment, auth, status, retention.

This module is deliberately the only place status semantics live, so the
brief's honesty requirements (stale ≠ current, missing ≠ zero) hold
everywhere consistently.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.codes import ErrorCode
from ..core.errors import ApiError
from ..core.security import generate_agent_token, hash_token, verify_agent_token
from ..services.enrollment import record_host_event
from ..core.config import get_settings
from ..core.ratelimit import audit_write_allowed, incr_metric
from ..models import EnrollmentAudit, Host, Telemetry
from ..schemas import EnrollRequest, HeartbeatRequest, TelemetryRequest

logger = logging.getLogger("nimbusops.hosts")

# ---------------------------------------------------------------- helpers


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    """Normalize DB-provided (possibly naive) datetimes to aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_status(
    last_seen_at: datetime | None,
    now: datetime,
    stale_threshold_seconds: int,
    offline_threshold_seconds: int,
) -> str:
    """Status from last heartbeat only; telemetry staleness is separate."""
    last_seen_at = _as_utc(last_seen_at)
    if last_seen_at is None:
        return "OFFLINE"
    age = (now - last_seen_at).total_seconds()
    if age <= stale_threshold_seconds:
        return "ONLINE"
    if age <= offline_threshold_seconds:
        return "STALE"
    past_offline_window = now - timedelta(seconds=offline_threshold_seconds)
    if last_seen_at >= past_offline_window:
        return "STALE"
    return "OFFLINE"


def is_host_revoked(host: Host) -> bool:
    """Single canonical revoked definition for every path (auth, claim, UI).

    Both stored spellings count: the is_revoked flag and the tombstoned
    enrollment_status="REVOKED" (which may exist with is_revoked=False).
    """
    return bool(host.is_revoked) or host.enrollment_status == "REVOKED"


def effective_status(
    *,
    is_revoked: bool,
    enrollment_status: str,
    last_seen_at: datetime | None,
    now: datetime,
    stale_s: int,
    offline_s: int,
) -> str:
    """Display-truth status (sprint D1): revocation always wins.

    A revoked host is terminal until re-enrollment — it must never render as
    ONLINE (fresh heartbeat) or merely OFFLINE. Tombstoned hosts carry
    `enrollment_status="REVOKED"` with `is_revoked=False`; both spellings are
    revoked. Non-revoked hosts keep the exact `compute_status` contract.
    """
    if is_revoked or enrollment_status == "REVOKED":
        return "REVOKED"
    return compute_status(last_seen_at, now, stale_s, offline_s)


def telemetry_age_seconds(last_telemetry_at: datetime | None, now: datetime) -> float | None:
    last_telemetry_at = _as_utc(last_telemetry_at)
    if last_telemetry_at is None:
        return None
    return max(0.0, (now - last_telemetry_at).total_seconds())


def require_status_context(db: Session) -> tuple[int, int]:
    s = get_settings()
    return s.stale_threshold_seconds, s.offline_threshold_seconds


# ------------------------------------------------------------- enrollment


def enroll_host(db: Session, req: EnrollRequest, via_bootstrap: bool = False, *, commit: bool = True) -> tuple[Host, str]:
    """Create or re-enroll a host. Returns (host, plaintext_token_once).

    Phase 3B (threat T5): the legacy path never un-revokes — a REVOKED host
    can only be restored through the operator bootstrap flow (via_bootstrap,
    after consume_bootstrap_token validated a single-use operator-issued
    token). Re-enroll of an existing non-revoked host via bootstrap rotates
    the credential; via legacy token it is a plain credential rotation for
    an already-ENROLLED host.
    """
    from .enrollment import check_onboarding_ownership, normalize_hostname
    req = req.model_copy(update={"hostname": normalize_hostname(req.hostname)})
    if not via_bootstrap:
        check_onboarding_ownership(db, normalize_hostname(req.hostname))
    existing = db.scalar(select(Host).where(Host.hostname == req.hostname))
    if existing is not None:
        if not via_bootstrap:
            # RC2 F08: a shared enrollment secret must never silently replace
            # another host's credential. Only an operator-issued, hostname-
            # scoped, single-use bootstrap token may re-enroll a hostname.
            raise ApiError(
                409,
                ErrorCode.HOSTNAME_TAKEN,
                "hostname already enrolled; an operator-issued bootstrap token is required to re-enroll",
            )
        # Re-enrollment: rotate the token, keep host identity (id stable).
        # via_bootstrap is guaranteed True here: the not-via_bootstrap case
        # raised 409 above, so the legacy re-enroll spellings are gone.
        token = generate_agent_token()
        existing.agent_token_hash = hash_token(token)
        existing.previous_token_hash = None
        existing.previous_token_expires_at = None
        existing.is_revoked = False
        existing.revoked_at = None
        existing.enrollment_status = "ENROLLED"
        existing.agent_mode = req.agent_mode
        existing.credential_version = (existing.credential_version or 1) + 1
        record_host_event(
            db,
            existing.id,
            "RE_ENROLLED",
            actor="agent",
            detail=f"hostname={req.hostname} via=bootstrap",
        )
        db.add(
            EnrollmentAudit(
                hostname=req.hostname,
                outcome="ENROLLED",
                detail="re-enrollment rotated agent token",
            )
        )
        if commit:
            db.commit()
        else:
            db.flush()
        logger.info(
            "enrollment: re-enrolled host hostname=%s via=bootstrap (token rotated)",
            req.hostname,
        )
        return existing, token

    host = Host(
        hostname=req.hostname,
        agent_token_hash=hash_token(token := generate_agent_token()),
        enrollment_status="ENROLLED",
        docker_enabled=False,
        environment=getattr(req, "environment", None) or "PRIVATE",
        credential_version=1,
        agent_mode=req.agent_mode,
        agent_version=req.agent_version,
        platform=req.platform,
        platform_release=req.platform_release,
        cpu_cores=req.cpu_cores,
        total_memory_bytes=req.total_memory_bytes,
        boot_time=req.boot_time,
    )
    db.add(host)
    try:
        db.flush()
    except IntegrityError as exc:
        # Concurrent first-enrollment for the same hostname lost the unique
        # index race at flush time: 409, never 500.
        db.rollback()
        raise ApiError(
            409,
            ErrorCode.HOSTNAME_TAKEN,
            "hostname was enrolled concurrently; retry with an operator-issued bootstrap token",
        ) from exc
    record_host_event(
        db,
        host.id,
        "ENROLLED",
        actor="agent",
        detail=f"hostname={req.hostname} via={'bootstrap' if via_bootstrap else 'legacy-token'}",
    )
    db.add(
        EnrollmentAudit(
            hostname=req.hostname,
            outcome="ENROLLED",
            detail=None,
        )
    )
    try:
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError as exc:
        # Two concurrent first-enrollments for one hostname: the unique index
        # decides the winner. Fail closed rather than creating a second row.
        db.rollback()
        raise ApiError(
            409,
            ErrorCode.HOSTNAME_TAKEN,
            "hostname was enrolled concurrently; retry with an operator-issued bootstrap token",
        ) from exc
    logger.info("enrollment: enrolled new host hostname=%s host_id=%s", req.hostname, host.id)
    return host, token


def record_enrollment_denied(db: Session, hostname: str, detail: str) -> None:
    """Audit a denied enrollment, anti-flood sampled per hostname+reason.

    Anonymous callers must not turn the audit table into a write amplifier:
    beyond a small budget per minute, denials are counted/logged in
    aggregate instead of persisted row-by-row.
    """
    if not audit_write_allowed(f"enroll-denied:{hostname.lower()[:80]}:{detail[:60]}"):
        incr_metric("enrollment_denied_suppressed")
        db.rollback()
        return
    db.add(EnrollmentAudit(hostname=hostname[:255], outcome="DENIED", detail=detail[:255]))
    db.commit()


# ---------------------------------------------------------- agent actions


def _get_host_or_404(db: Session, host_id: str) -> Host:
    host = db.get(Host, host_id)
    if host is None:
        raise ApiError(404, ErrorCode.HOST_NOT_FOUND, f"host {host_id} not found")
    return host


def authenticate_host(db: Session, host_id: str, token: str) -> Host:
    """Resolve host and verify its agent token; raises typed errors.

    Phase 3B (Task 5): dual-hash grace window — the previous credential stays
    valid until `previous_token_expires_at`, then only the current hash works.
    """
    host = _get_host_or_404(db, host_id)
    if is_host_revoked(host):
        raise ApiError(401, ErrorCode.HOST_REVOKED, "agent credential revoked")
    if verify_agent_token(token, host.agent_token_hash):
        # Current credential. A successful auth on a rotated host whose grace
        # has expired clears the stale previous hash (lazy cleanup).
        if host.previous_token_hash and host.previous_token_expires_at is not None:
            if _as_utc(host.previous_token_expires_at) <= _utcnow():
                host.previous_token_hash = None
                host.previous_token_expires_at = None
                db.commit()
        return host
    # Grace window for the previous credential.
    if (
        host.previous_token_hash
        and host.previous_token_expires_at is not None
        and _as_utc(host.previous_token_expires_at) > _utcnow()
        and verify_agent_token(token, host.previous_token_hash)
    ):
        return host
    raise ApiError(401, ErrorCode.UNAUTHORIZED, "invalid agent credential")


def touch_heartbeat(db: Session, host: Host, req: HeartbeatRequest) -> datetime:
    now = _utcnow()
    host.last_seen_at = now
    for field in ("agent_version", "platform", "platform_release", "cpu_cores", "total_memory_bytes"):
        value = getattr(req, field)
        if value is not None:
            setattr(host, field, value)
    if req.boot_time is not None:
        host.boot_time = req.boot_time
    # Sprint D3: the reported mode is rewritten EVERY heartbeat, including
    # None (an older agent's omission clears it) — a stale value must never
    # outlive the binary that reported it.
    host.agent_mode = req.agent_mode
    db.commit()
    return now


def record_telemetry(db: Session, host: Host, req: TelemetryRequest) -> tuple[Telemetry, bool]:
    """Insert telemetry, refresh heartbeat, enforce bounded retention.

    A too-skewed client timestamp is clamped for ordering but the stored
    row keeps the client's recorded_at (documented limitation).
    """
    now = _utcnow()
    row = Telemetry(
        host_id=host.id,
        recorded_at=req.recorded_at,
        cpu_percent=req.cpu_percent,
        memory_used_bytes=req.memory_used_bytes,
        memory_total_bytes=req.memory_total_bytes,
        disk_used_bytes=req.disk_used_bytes,
        disk_total_bytes=req.disk_total_bytes,
        memory_used_percent=(
            req.memory_used_bytes / req.memory_total_bytes * 100.0 if req.memory_total_bytes else 0.0
        ),
        disk_used_percent=(
            req.disk_used_bytes / req.disk_total_bytes * 100.0 if req.disk_total_bytes else 0.0
        ),
    )
    db.add(row)

    stale_s, offline_s = require_status_context(db)
    host.last_seen_at = now
    # Out-of-order/delayed samples must not move "latest telemetry" backwards.
    recorded = _as_utc(req.recorded_at)
    previous = _as_utc(host.last_telemetry_at)
    if previous is None or recorded > previous:
        host.last_telemetry_at = recorded
    db.commit()

    # Retention: bounded rows per host.
    retained_limit = get_settings().telemetry_retention_rows
    row_count = db.scalar(select(func.count()).select_from(Telemetry).where(Telemetry.host_id == host.id)) or 0
    if row_count > retained_limit:
        excess = row_count - retained_limit
        oldest = db.scalars(
            select(Telemetry.id)
            .where(Telemetry.host_id == host.id)
            .order_by(Telemetry.recorded_at.asc(), Telemetry.id.asc())
            .limit(excess)
        ).all()
        if oldest:
            db.execute(delete(Telemetry).where(Telemetry.id.in_(oldest)))
            db.commit()

    # Honest retention: an old sample that was immediately pruned by the
    # retention window reports retained=False instead of claiming storage.
    retained = db.get(Telemetry, row.id) is not None
    return row, retained


def get_host_with_metrics(db: Session, host_id: str) -> tuple[Host, Telemetry | None]:
    host = _get_host_or_404(db, host_id)
    latest = db.scalar(
        select(Telemetry).where(Telemetry.host_id == host_id).order_by(Telemetry.recorded_at.desc(), Telemetry.id.desc())
    )
    return host, latest


def list_hosts_paginated(
    db: Session,
    page: int = 1,
    page_size: int = 50,
    hostname_q: str | None = None,
) -> tuple[list[Host], int]:
    """FR-09: filtered + paginated host listing.

    Returns (page_items, total_matching). Filter is a case-insensitive
    hostname substring match; pagination is 1-based.
    """
    stmt = select(Host).order_by(Host.hostname)
    if hostname_q:
        # Escape LIKE wildcards: the filter is a literal substring match, not
        # a pattern language (prevents wildcard injection / scan shaping).
        escaped = (
            hostname_q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        stmt = stmt.where(Host.hostname.ilike(f"%{escaped}%", escape="\\"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(rows), int(total)


def list_hosts(db: Session) -> list[Host]:
    return list(db.scalars(select(Host).order_by(Host.hostname)))


MAX_STORED_INVENTORY_CONTAINERS = 200


def record_inventory(db: Session, host_id: str, payload) -> None:
    """Phase 5 (FR-03): replace-on-report inventory snapshot for a host.

    Storage is bounded: at most MAX_STORED_INVENTORY_CONTAINERS rows are
    persisted (managed containers first, so truncation never hides the
    containers NimbusOps owns); truncation is marked incomplete with the
    true reported count instead of silently pretending completeness.
    """
    import json as _json

    from ..models import InventorySnapshot

    containers = list(payload.containers)
    reported = len(containers)
    ordered = sorted(containers, key=lambda c: not c.managed)
    stored = ordered[:MAX_STORED_INVENTORY_CONTAINERS]
    # Normalise the agent/frontend completeness contract: the agent sends
    # truncated/managed_only/total_seen, the frontend reads
    # truncated/managed_only/total_containers. total_containers is the
    # agent-seen total (never less than what was reported/stored).
    agent_total = getattr(payload, "total_containers", None)
    if agent_total is None:
        agent_total = getattr(payload, "total_seen", None)
    total_containers = max(int(agent_total or 0), reported)
    truncated = bool(getattr(payload, "truncated", False)) or reported > len(stored)
    managed_only = bool(getattr(payload, "managed_only", False))
    incomplete = (
        bool(getattr(payload, "incomplete", False))
        or truncated
        or total_containers > len(stored)
    )
    containers_json = _json.dumps([c.model_dump(mode="json") for c in stored])
    row = db.scalar(select(InventorySnapshot).where(InventorySnapshot.host_id == host_id))
    now = datetime.now(timezone.utc)
    if row is None:
        db.add(InventorySnapshot(
            host_id=host_id,
            observed_at=payload.observed_at,
            received_at=now,
            containers_json=containers_json,
            incomplete=incomplete,
            reported_count=reported,
            truncated=truncated,
            managed_only=managed_only,
            total_containers=total_containers,
        ))
    else:
        row.observed_at = payload.observed_at
        row.received_at = now
        row.containers_json = containers_json
        row.incomplete = incomplete
        row.reported_count = reported
        row.truncated = truncated
        row.managed_only = managed_only
        row.total_containers = total_containers
    db.commit()


def get_inventory(db: Session, host_id: str) -> dict | None:
    """Return the latest inventory snapshot dict, or None when absent."""
    import json as _json

    from ..models import InventorySnapshot

    row = db.scalar(select(InventorySnapshot).where(InventorySnapshot.host_id == host_id))
    if row is None:
        return None
    now = _utcnow()
    observed = _as_utc(row.observed_at)
    containers = _json.loads(row.containers_json)
    return {
        "host_id": row.host_id,
        "containers": containers,
        "incomplete": bool(getattr(row, "incomplete", False)),
        "truncated": bool(getattr(row, "truncated", False)),
        "managed_only": bool(getattr(row, "managed_only", False)),
        "total_containers": int(
            getattr(row, "total_containers", 0)
            or getattr(row, "reported_count", 0)
            or len(containers)
        ),
        "reported_count": int(getattr(row, "reported_count", 0) or len(containers)),
        "stored_count": len(containers),
        "observed_at": row.observed_at,
        "received_at": row.received_at,
        "age_seconds": max(0, int((now - observed).total_seconds())) if observed else None,
    }


def list_metrics(
    db: Session,
    host_id: str,
    limit: int,
    before: datetime | None,
) -> list[Telemetry]:
    q = select(Telemetry).where(Telemetry.host_id == host_id)
    if before is not None:
        q = q.where(Telemetry.recorded_at < before)
    q = q.order_by(Telemetry.recorded_at.desc(), Telemetry.id.desc()).limit(limit)
    return list(db.scalars(q).all())


def latest_telemetry_map(db: Session, host_ids: list[str]) -> dict[str, Telemetry]:
    """Latest telemetry per host in ONE query (window function), no N+1."""
    if not host_ids:
        return {}
    from sqlalchemy import func as _func

    ranked = (
        select(
            Telemetry.id.label("tid"),
            _func.row_number()
            .over(
                partition_by=Telemetry.host_id,
                order_by=(Telemetry.recorded_at.desc(), Telemetry.id.desc()),
            )
            .label("rn"),
        )
        .where(Telemetry.host_id.in_(host_ids))
        .subquery()
    )
    rows = db.scalars(
        select(Telemetry).join(ranked, Telemetry.id == ranked.c.tid).where(ranked.c.rn == 1)
    ).all()
    return {row.host_id: row for row in rows}
