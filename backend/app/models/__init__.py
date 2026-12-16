"""ORM models: hosts, latest telemetry, and telemetry history."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class Host(Base):
    __tablename__ = "hosts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    hostname: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    agent_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    enrolled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Phase 3B: lifecycle state machine (PENDING → ENROLLED → ONLINE/STALE/OFFLINE → REVOKED).
    # PENDING exists only between bootstrap-token issuance and enrollment completion;
    # enroll_host writes ENROLLED directly.
    enrollment_status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    # Phase 3B: Docker operations are disabled by default until separately authorized.
    docker_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Phase 3B: bumped on operator-initiated credential rotation.
    credential_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # Phase 3B (Task 5): rotation grace window — previous credential hash stays
    # valid until this instant, then the dual-hash check drops it.
    previous_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    previous_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Sprint D3: mode the RUNNING agent reports via heartbeat (executor |
    # telemetry-only). Nullable: NULL means "not reported" (older agent) —
    # never guessed from docker_enabled. Every heartbeat rewrites it,
    # including back to NULL, so a stale value cannot outlive its binary.
    agent_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)

    # Agent-reported metadata (heartbeat-refreshed).
    agent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    platform: Mapped[str | None] = mapped_column(String(255), nullable=True)
    platform_release: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cpu_cores: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_memory_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    boot_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Phase 4 (FR-19): deployment environment grouping metadata.
    environment: Mapped[str] = mapped_column(String(16), nullable=False, default="PRIVATE")

    # Connectivity
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_telemetry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Sprint 5 (§15.2): bumped on every revocation-changing credential event;
    # provisioning candidates are fenced against this counter.
    revocation_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class Telemetry(Base):
    __tablename__ = "telemetry"
    __table_args__ = (
        Index("ix_telemetry_host_recorded", "host_id", "recorded_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    host_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("hosts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    cpu_percent: Mapped[float] = mapped_column(Float, nullable=False)
    memory_used_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    memory_total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    disk_used_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    disk_total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    memory_used_percent: Mapped[float] = mapped_column(Float, nullable=False)
    disk_used_percent: Mapped[float] = mapped_column(Float, nullable=False)


class EnrollmentAudit(Base):
    """Append-only audit of enrollment attempts (no tokens stored)."""

    __tablename__ = "enrollment_audit"
    __table_args__ = (Index("ix_enrollment_audit_at", "at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)  # ENROLLED | DENIED | DISABLED
    detail: Mapped[str | None] = mapped_column(String(255), nullable=True)


# ------------------------------------------------------------------ Phase 2


class DeploymentTemplate(Base):
    """Approved application template. Seeded on startup; operator-safe by construction."""

    __tablename__ = "deployment_templates"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(String(512), nullable=True)
    image: Mapped[str] = mapped_column(String(255), nullable=False)
    container_port: Mapped[int] = mapped_column(Integer, nullable=False)
    host_port: Mapped[int] = mapped_column(Integer, nullable=False)
    is_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ManagedDeployment(Base):
    """A deployed application instance on one host (stable identity across redeploys)."""

    __tablename__ = "managed_deployments"
    __table_args__ = (
        Index("ix_managed_deploy_host_template", "host_id", "template_key", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    host_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("hosts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    template_key: Mapped[str] = mapped_column(
        String(64), ForeignKey("deployment_templates.key"), nullable=False
    )
    container_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class DeploymentOperation(Base):
    """One durable operation against a managed deployment (deploy/start/stop)."""

    __tablename__ = "deployment_operations"
    __table_args__ = (
        Index("ix_ops_deployment_created", "deployment_id", "created_at"),
        Index("ix_ops_host_status", "host_id", "status"),
        # Reconciler sweep + retention pruning.
        Index("ix_ops_status_timeout", "status", "timeout_at"),
        Index("ix_ops_status_completed", "status", "completed_at"),
        # RC2 F07: at most one nonterminal operation per deployment, enforced
        # by the database (not just a read-then-write check).
        Index(
            "ux_ops_inflight_deployment",
            "deployment_id",
            unique=True,
            sqlite_where=text("status IN ('QUEUED','RUNNING')"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    deployment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("managed_deployments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    host_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    op_type: Mapped[str] = mapped_column(String(16), nullable=False)  # DEPLOY | START | STOP | RESTART
    # QUEUED | RUNNING | SUCCEEDED | FAILED | UNKNOWN
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="QUEUED")
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Phase 3B: claim deadline; RUNNING ops past this point are re-queued by the reconciler.
    timeout_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # RC2 F07: fencing counter, incremented on every claim. A result carrying a
    # stale generation is refused so a delayed reply cannot win after a requeue.
    claim_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Verifiable evidence the agent reported (container id, http probe, etc.).
    result_json: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)


class OperationEvent(Base):
    """Append-only event log for operations (no secrets; sanitized messages)."""

    __tablename__ = "operation_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    operation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("deployment_operations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event: Mapped[str] = mapped_column(String(32), nullable=False)  # CREATED | CLAIMED | RESULT | TIMED_OUT
    detail: Mapped[str | None] = mapped_column(String(512), nullable=True)


# ------------------------------------------------------------------ Phase 3B


class BootstrapToken(Base):
    __table_args__ = (
        Index(
            "ux_bootstrap_tokens_active_hostname",
            "hostname",
            unique=True,
            sqlite_where=text("consumed_at IS NULL AND revoked_at IS NULL"),
        ),
    )
    """Single-use, short-lived enrollment token issued by an operator.

    The plaintext token is shown once in the operator UI and never stored;
    only the keyed SHA-256 hash is persisted (same scheme as agent tokens).
    Consumption is an atomic single-row UPDATE — see services.enrollment.
    """

    __tablename__ = "bootstrap_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    hostname: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)  # operator id
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consumed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)  # host id
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Sprint D2: enrollment intent enforced at issue AND consumption.
    # 'enroll' (default; legacy rows backfill to this) requires the hostname to
    # be new; 'reenroll' requires an existing host and is the only un-revoke path.
    intent: Mapped[str] = mapped_column(String(16), nullable=False, default="enroll")


class Operator(Base):
    """Operator account. Passwords use a real KDF (never the fast token hash)."""

    __tablename__ = "operators"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="VIEWER")  # ADMIN | VIEWER
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class OperatorSession(Base):
    """Operator session token (hashed at rest; TTL enforced at verification)."""

    __tablename__ = "operator_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    operator_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Idle-timeout bookkeeping; NULL on legacy rows = created_at is the
    # last-activity baseline.
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HostEvent(Base):
    """Append-only host lifecycle audit (enrollment, rotation, revocation).

    detail is sanitized: never token material, bounded length.
    """

    __tablename__ = "host_events"
    __table_args__ = (Index("ix_host_events_host", "host_id", "at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    host_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    event: Mapped[str] = mapped_column(String(32), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)  # operator username or "agent"
    detail: Mapped[str | None] = mapped_column(String(512), nullable=True)


class InventorySnapshot(Base):
    """Phase 5 (FR-03): latest Docker inventory per host (replace-on-report).

    One row per host (host_id unique): the agent's most recent read-only
    `docker ps` snapshot. Rows are REPLACED, never appended, so the API
    always reflects the newest observation with its own observed_at.
    """

    __tablename__ = "inventory_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    host_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("hosts.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    containers_json: Mapped[str] = mapped_column(String(65535), nullable=False, default="[]")
    # Honest truncation marker: True when the agent reported more containers
    # than the backend stores (or flagged its own snapshot incomplete).
    incomplete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reported_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Frontend completeness contract (see schemas.InventoryPayload):
    # truncated/managed_only/total_containers travel with the snapshot so
    # the UI can label partial, managed-only inventories honestly.
    truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    managed_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    total_containers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


# ------------------------------------------------------------------ Sprint 5


from .provisioning import (  # noqa: E402
    ProvisioningAttempt,
    ProvisioningChallenge,
    ProvisioningConnection,
    ProvisioningCredentialCommit,
    ProvisioningEvent,
    ProvisioningGrant,
    ProvisioningJob,
    ProvisioningMachine,
    ProvisioningOwnership,
    ProvisioningReceipt,
    ProvisioningRequest,
    ProvisioningTarget,
    ProvisioningValidation,
)

__all__ = [
    "Base",
    "BootstrapToken",
    "DeploymentOperation",
    "DeploymentTemplate",
    "EnrollmentAudit",
    "Host",
    "HostEvent",
    "InventorySnapshot",
    "ManagedDeployment",
    "Operator",
    "OperatorSession",
    "OperationEvent",
    "ProvisioningAttempt",
    "ProvisioningChallenge",
    "ProvisioningConnection",
    "ProvisioningCredentialCommit",
    "ProvisioningEvent",
    "ProvisioningGrant",
    "ProvisioningJob",
    "ProvisioningMachine",
    "ProvisioningOwnership",
    "ProvisioningReceipt",
    "ProvisioningRequest",
    "ProvisioningTarget",
    "ProvisioningValidation",
    "Telemetry",
    "new_uuid",
    "utcnow",
]
