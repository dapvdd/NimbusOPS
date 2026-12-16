"""Bounded in-memory sliding-window rate limiting + audit anti-flood.

Single-process control plane (one uvicorn worker): in-memory state is the
documented design. A multi-worker deployment would need shared state
(Redis/DB) — limits here are per-process and reset on restart.
"""

from __future__ import annotations

import logging
from collections import deque
from datetime import datetime, timedelta, timezone
from threading import Lock

logger = logging.getLogger("nimbusops.ratelimit")

MAX_TRACKED_KEYS = 10_000


class SlidingWindowLimiter:
    """Per-key sliding window with bounded memory (oldest keys evicted)."""

    def __init__(self, max_keys: int = MAX_TRACKED_KEYS) -> None:
        self._attempts: dict[str, deque[datetime]] = {}
        self._lock = Lock()
        self._max_keys = max_keys

    def allow(self, key: str, limit: int, window_seconds: int,
              now: datetime | None = None) -> bool:
        """Record an attempt; True when within budget, False when exceeded.

        Exceeded attempts are NOT recorded, so the window drains from the
        oldest accepted attempt (no self-extending lockout).
        """
        now = now or datetime.now(timezone.utc)
        window = timedelta(seconds=window_seconds)
        with self._lock:
            if key not in self._attempts and len(self._attempts) >= self._max_keys:
                for k in list(self._attempts):
                    dq = self._attempts[k]
                    if not dq or now - dq[-1] > window:
                        del self._attempts[k]
                while len(self._attempts) >= self._max_keys:
                    self._attempts.pop(next(iter(self._attempts)))
            attempts = self._attempts.setdefault(key, deque())
            while attempts and now - attempts[0] > window:
                attempts.popleft()
            if len(attempts) >= limit:
                return False
            attempts.append(now)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()


# Shared limiters (per-process; see module docstring).
login_limiter = SlidingWindowLimiter()
enrollment_limiter = SlidingWindowLimiter()

# Audit anti-flood: anonymous failures must not become a DB write amplifier.
# At most _AUDIT_BUDGET rows per key per window are persisted; the rest are
# counted and logged in aggregate.
_audit_limiter = SlidingWindowLimiter()
_suppressed: dict[str, int] = {}
_suppressed_lock = Lock()
AUDIT_BUDGET = 5
AUDIT_WINDOW_SECONDS = 60


def audit_write_allowed(key: str) -> bool:
    if _audit_limiter.allow(key, AUDIT_BUDGET, AUDIT_WINDOW_SECONDS):
        return True
    with _suppressed_lock:
        count = _suppressed.get(key, 0) + 1
        _suppressed[key] = count
        if len(_suppressed) > MAX_TRACKED_KEYS:
            _suppressed.pop(next(iter(_suppressed)))
    if count in (1, 10, 100, 1000):
        logger.warning(
            "audit anti-flood: suppressed %d audit writes for key=%s", count, key[:80]
        )
    return False


def suppressed_audit_writes() -> int:
    with _suppressed_lock:
        return sum(_suppressed.values())


# ---------------------------------------------------------------- metrics
_metrics_lock = Lock()
_metrics: dict[str, int] = {}


def incr_metric(name: str, amount: int = 1) -> None:
    with _metrics_lock:
        _metrics[name] = _metrics.get(name, 0) + amount


def metrics_snapshot() -> dict[str, int]:
    with _metrics_lock:
        snap = dict(_metrics)
    snap["audit_writes_suppressed"] = suppressed_audit_writes()
    return snap
