"""Retention pruning for audit/session/operation history.

Config-driven (days), run periodically from the app lifespan loop.
Active data is never pruned: live sessions, QUEUED/RUNNING operations,
and unconsumed/unexpired bootstrap tokens always survive.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, or_
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..models import (
    BootstrapToken,
    DeploymentOperation,
    EnrollmentAudit,
    HostEvent,
    OperatorSession,
)

logger = logging.getLogger("nimbusops.retention")


def prune_old_records(db: Session, now: datetime | None = None) -> dict[str, int]:
    settings = get_settings()
    now = now or datetime.now(timezone.utc)
    audit_cutoff = now - timedelta(days=settings.audit_retention_days)
    session_cutoff = now - timedelta(days=settings.session_retention_days)
    op_cutoff = now - timedelta(days=settings.operation_retention_days)

    counts: dict[str, int] = {}
    counts["enrollment_audit"] = db.execute(
        delete(EnrollmentAudit).where(EnrollmentAudit.at < audit_cutoff)
    ).rowcount
    counts["host_events"] = db.execute(
        delete(HostEvent).where(HostEvent.at < audit_cutoff)
    ).rowcount
    # Sessions: only expired or revoked ones past the retention window.
    counts["operator_sessions"] = db.execute(
        delete(OperatorSession).where(
            or_(
                OperatorSession.expires_at < session_cutoff,
                OperatorSession.revoked_at.is_not(None)
                & (OperatorSession.revoked_at < session_cutoff),
            )
        )
    ).rowcount
    # Operations: terminal only, completed before the cutoff. Operation
    # events cascade with their operation.
    counts["deployment_operations"] = db.execute(
        delete(DeploymentOperation).where(
            DeploymentOperation.status.in_(("SUCCEEDED", "FAILED", "UNKNOWN")),
            DeploymentOperation.completed_at.is_not(None),
            DeploymentOperation.completed_at < op_cutoff,
        )
    ).rowcount
    # Bootstrap tokens: consumed/revoked/expired past the audit window.
    counts["bootstrap_tokens"] = db.execute(
        delete(BootstrapToken).where(
            or_(
                BootstrapToken.consumed_at.is_not(None)
                & (BootstrapToken.consumed_at < audit_cutoff),
                BootstrapToken.revoked_at.is_not(None)
                & (BootstrapToken.revoked_at < audit_cutoff),
                BootstrapToken.expires_at < audit_cutoff,
            )
        )
    ).rowcount
    db.commit()
    if any(counts.values()):
        logger.info("retention: pruned %s", counts)
    return counts
