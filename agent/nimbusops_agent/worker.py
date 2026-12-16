"""Agent command worker: bounded polling, fail-closed dispatch, recoverable results.

Outbound-only: the agent POSTs /agents/commands/poll and
/agents/commands/{id}/result. No inbound ports.

Guarantees:
- Docker dispatch requires an explicit, *fresh* ``docker_enabled is True``
  from the last heartbeat (see SenderCommandAdapter: a heartbeat verdict
  older than its TTL is treated as unknown). Missing, unknown, stale, or
  disabled all fail closed: no Docker mutation, and an honest
  UNKNOWN/DOCKER_DISABLED result is reported.
- Poll failures are transient: bounded retries with short delay; exceeding
  the bound returns TRANSIENT_ERROR (loop continues on next cycle).
- AuthError propagates (credentials need operator action, per Phase 1
  semantics: not retried, loop stops).
- Journal-before-execution: an intent record is persisted (with bounded
  retry/backoff) BEFORE Docker is touched. If the journal cannot be
  written, the operation is NOT executed and NOT marked seen -- it stays
  claimable for a later cycle instead of being silently lost. The final
  outcome replaces the intent in the journal before delivery is attempted;
  ``_seen`` is only updated after a successful persist.
- A corrupt journal file is quarantined (renamed ``.corrupt-<timestamp>``)
  and a fresh journal started, so telemetry/heartbeat keep running; Docker
  execution stays fail-closed until the new journal proves writable.
- A redelivered operation with a pending outcome is reconciled by
  resubmitting the stored result with the newest claim generation, never
  by re-running Docker. A redelivered intent-only record (crash during
  execution) is reconciled as UNKNOWN/OUTCOME_JOURNAL_INCOMPLETE, never
  re-executed. Delivery uses bounded retries; the backend endpoint is
  idempotent.
- Pending outcomes retry with backoff across cycles and dead-letter after
  a bounded number of delivery cycles (kept in the journal, marked
  ``_dead_letter``, no longer retried, never silently dropped).
- ``_seen`` is bounded (LRU eviction of already-delivered ids).

Limits (stated honestly, not claimed as exactly-once):
- A crash between the executor returning and the final outcome replacing
  the intent record leaves an intent-only journal entry; on redelivery it
  is reported UNKNOWN rather than re-executed. This is at-least-once
  delivery with fail-closed execution, not exactly-once execution.
"""

from __future__ import annotations

import json
import logging
import os
import pathlib
import tempfile
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Protocol, cast

JsonObject = dict[str, Any]

logger = logging.getLogger("nimbusops.agent.worker")

MAX_SEEN = 1000
MAX_DELIVERY_CYCLES = 20
# First flush retries are immediate (a single network blip must not delay
# reconciliation); backoff applies from this many failed cycles onward.
BACKOFF_AFTER_CYCLES = 3
MAX_BACKOFF_SECONDS = 300.0
DEFAULT_DOCKER_ENABLED_TTL = 90.0


class WorkerOutcome(Enum):
    IDLE = "IDLE"
    EXECUTED = "EXECUTED"
    TRANSIENT_ERROR = "TRANSIENT_ERROR"


class CommandHttp(Protocol):
    def poll(self) -> JsonObject: ...

    def submit_result(
        self, operation_id: str, payload: JsonObject
    ) -> tuple[bool, str]: ...


class OutcomeStore(Protocol):
    """Durable journal of outcomes produced but not yet acknowledged."""

    def pending(self) -> dict[str, JsonObject]: ...

    def put(self, operation_id: str, result: JsonObject) -> None: ...

    def remove(self, operation_id: str) -> None: ...


class SenderCommandAdapter:
    """Adapts Sender (poll_commands/submit_command_result) to the worker protocol.

    The heartbeat's authoritative ``docker_enabled`` value lives on Sender,
    together with the monotonic time it was received. A verdict older than
    the TTL is stale: if heartbeats keep failing while polling still works,
    the agent must fail closed instead of executing on an old permission.
    Senders without a timestamp (test doubles) are taken at face value.
    """

    def __init__(self, sender: Any, *, docker_enabled_ttl: float | None = None,
                 monotonic_fn: Callable[[], float] = time.monotonic) -> None:
        self._sender = sender
        self._ttl = docker_enabled_ttl
        self._monotonic = monotonic_fn

    @property
    def docker_enabled(self) -> bool | None:
        """None means unknown/stale: treat as disabled."""
        value = getattr(self._sender, "docker_enabled", None)
        if not isinstance(value, bool):
            return None
        received_at = getattr(self._sender, "docker_enabled_at", None)
        if received_at is None:
            return value
        ttl = self._ttl
        if ttl is None:
            ttl = getattr(self._sender, "docker_enabled_ttl", DEFAULT_DOCKER_ENABLED_TTL)
        try:
            age = self._monotonic() - float(received_at)
        except (TypeError, ValueError):
            return None
        if age > float(ttl):
            logger.warning(
                "docker_enabled verdict is stale (age %.0fs > ttl %.0fs); failing closed",
                age, float(ttl),
            )
            return None
        return value

    def poll(self) -> JsonObject:
        return cast(JsonObject, self._sender.poll_commands())

    def submit_result(self, operation_id: str, payload: JsonObject) -> tuple[bool, str]:
        return cast(
            tuple[bool, str], self._sender.submit_command_result(operation_id, payload)
        )


class InMemoryOutcomeStore:
    """Non-durable default for callers that do not supply a journal."""

    healthy = True

    def __init__(self) -> None:
        self._data: dict[str, JsonObject] = {}

    def pending(self) -> dict[str, JsonObject]:
        return dict(self._data)

    def put(self, operation_id: str, result: JsonObject) -> None:
        self._data[operation_id] = result

    def remove(self, operation_id: str) -> None:
        self._data.pop(operation_id, None)


class FileOutcomeStore:
    """Atomic, owner-only JSON journal for pending operation outcomes.

    Uses temp-file + ``os.replace`` so a crash leaves either the previous
    valid journal or the new one — never a truncated document. The journal
    holds results/errors only, never credentials.

    A *corrupt* journal (unparseable / wrong shape) is quarantined to
    ``<name>.corrupt-<timestamp>`` and a fresh journal is started; the
    agent (heartbeat/telemetry) keeps running. ``healthy`` is True only
    once the fresh journal has proven writable -- until then the worker
    fails Docker execution closed. An *unreadable* journal (permission
    error etc.) still raises: silently discarding a journal we cannot
    even read could re-execute operations.
    """

    def __init__(self, path: pathlib.Path) -> None:
        self._path = pathlib.Path(path)
        self.quarantined_path: pathlib.Path | None = None
        self.healthy = True
        self._data = self._load()
        if self.quarantined_path is not None:
            # Prove the replacement journal is writable before Docker runs.
            try:
                self._persist()
            except OSError as exc:
                self.healthy = False
                logger.error(
                    "outcome journal quarantined to %s but new journal is "
                    "not writable (%s); Docker execution fail-closed",
                    self.quarantined_path, type(exc).__name__,
                )

    def _quarantine(self) -> dict[str, JsonObject]:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        target = self._path.with_name(f"{self._path.name}.corrupt-{ts}")
        counter = 1
        while target.exists():
            target = self._path.with_name(f"{self._path.name}.corrupt-{ts}-{counter}")
            counter += 1
        try:
            os.replace(self._path, target)
        except OSError as exc:
            raise RuntimeError("OUTCOME_JOURNAL_UNREADABLE") from exc
        self.quarantined_path = target
        logger.error(
            "corrupt outcome journal quarantined to %s; starting a fresh journal",
            target,
        )
        print(
            f"nimbusops-agent: corrupt outcome journal quarantined to {target}",
            flush=True,
        )
        return {}

    def _load(self) -> dict[str, JsonObject]:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            raise RuntimeError("OUTCOME_JOURNAL_UNREADABLE") from None
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return self._quarantine()
        if not isinstance(data, dict):
            return self._quarantine()
        if any(
            not isinstance(value, dict) or "status" not in value
            for value in data.values()
        ):
            return self._quarantine()
        return cast(dict[str, JsonObject], data)

    def _persist(self) -> None:
        payload = json.dumps(self._data, sort_keys=True)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".pending-", suffix=".tmp", dir=str(self._path.parent)
        )
        tmp = pathlib.Path(tmp_name)
        try:
            try:
                os.fchmod(fd, 0o600)
            except (AttributeError, OSError, NotImplementedError):
                pass
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self._path)
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                tmp.unlink()
            except OSError:
                pass
            raise
        self.healthy = True

    def pending(self) -> dict[str, JsonObject]:
        return dict(self._data)

    def put(self, operation_id: str, result: JsonObject) -> None:
        previous = self._data.get(operation_id)
        self._data[operation_id] = result
        try:
            self._persist()
        except BaseException:
            # Roll back in-memory state so it never claims durability the
            # disk does not have.
            if previous is None:
                self._data.pop(operation_id, None)
            else:
                self._data[operation_id] = previous
            self.healthy = False
            raise

    def remove(self, operation_id: str) -> None:
        if operation_id in self._data:
            previous = self._data.pop(operation_id)
            try:
                self._persist()
            except BaseException:
                self._data[operation_id] = previous
                self.healthy = False
                raise


class CommandWorker:
    def __init__(
        self,
        http: CommandHttp,
        executor: Any,
        poll_retry: int = 3,
        retry_delay: float = 1.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        outcome_store: OutcomeStore | None = None,
        *,
        max_seen: int = MAX_SEEN,
        max_delivery_cycles: int = MAX_DELIVERY_CYCLES,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        if isinstance(poll_retry, bool) or not (1 <= int(poll_retry) <= 10):
            raise ValueError("poll_retry must be within [1, 10]")
        if isinstance(retry_delay, bool) or not (0 <= float(retry_delay) <= 60):
            raise ValueError("retry_delay must be within [0, 60] seconds")
        self._http = http
        self._executor = executor
        self._poll_retry = int(poll_retry)
        self._retry_delay = float(retry_delay)
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._store = outcome_store or InMemoryOutcomeStore()
        self._outcomes: dict[str, JsonObject] = self._store.pending()
        self._max_seen = max(16, int(max_seen))
        self._max_delivery_cycles = max(1, int(max_delivery_cycles))
        # Anything with a pending outcome must never be executed again.
        # Bounded LRU: delivered ids are evicted oldest-first.
        self._seen: OrderedDict[str, None] = OrderedDict(
            (op_id, None) for op_id in self._outcomes
        )
        self._delivery_cycles: dict[str, int] = {}
        self._next_delivery_at: dict[str, float] = {}

    # ------------------------------------------------------------- helpers

    @property
    def dead_letter_ids(self) -> list[str]:
        return [
            op_id for op_id, result in self._outcomes.items()
            if result.get("_dead_letter")
        ]

    def _mark_seen(self, op_id: str) -> None:
        self._seen[op_id] = None
        self._seen.move_to_end(op_id)
        while len(self._seen) > self._max_seen:
            evicted, _ = self._seen.popitem(last=False)
            if evicted in self._outcomes:
                # Never evict an undelivered outcome's guard.
                self._seen[evicted] = None
                self._seen.move_to_end(evicted)
                break

    def _persist_with_retry(self, op_id: str, result: JsonObject) -> bool:
        """Persist with bounded exponential backoff. True iff durable."""
        delay = self._retry_delay
        for attempt in range(1, self._poll_retry + 1):
            try:
                self._store.put(op_id, result)
                return True
            except Exception as exc:  # noqa: BLE001 - journal boundary
                logger.error(
                    "outcome journal write failed for op %s (attempt %d/%d): %s",
                    op_id, attempt, self._poll_retry, type(exc).__name__,
                )
                if attempt < self._poll_retry:
                    self._sleep(delay)
                    delay = min(delay * 2, MAX_BACKOFF_SECONDS)
        return False

    # ------------------------------------------------------------- main

    def poll_once(self) -> WorkerOutcome:
        flushed = self._flush_pending()
        commands = self._poll_with_retry()
        if commands is None:
            return WorkerOutcome.TRANSIENT_ERROR
        executed_any = flushed
        journal_blocked = False
        for cmd in commands:
            if not isinstance(cmd, dict):
                continue
            op_id = str(cmd.get("id", ""))
            if not op_id:
                continue
            if op_id in self._seen:
                # Outcome produced by this or a previous process. Reconcile
                # by resubmitting it — never by running Docker again.
                if op_id in self._outcomes:
                    self._reconcile_redelivery(op_id, cmd)
                continue

            # Journal-before-execution: prove we can durably record the
            # outcome before causing any side effect. If we cannot, do not
            # execute and do not mark seen -- the operation is not lost,
            # it will be redelivered after its claim expires.
            intent: JsonObject = {
                "status": "UNKNOWN",
                "result": None,
                "error_code": "EXECUTION_IN_PROGRESS",
                "error_message": "operation execution started; outcome not yet recorded",
                "_intent": True,
            }
            if cmd.get("claim_generation") is not None:
                intent["claim_generation"] = cmd["claim_generation"]
            # Note: a previously-unhealthy journal still gets a persist
            # attempt each cycle, so recovery needs no agent restart; the
            # attempt itself is the health proof.
            if not self._persist_with_retry(op_id, intent):
                logger.error(
                    "refusing to execute op %s: outcome journal is not writable",
                    op_id,
                )
                journal_blocked = True
                continue
            self._outcomes[op_id] = intent

            # Fail closed: no explicit fresh authorization, no mutation.
            if getattr(self._http, "docker_enabled", None) is not True:
                payload = {
                    "status": "UNKNOWN",
                    "result": None,
                    "error_code": "DOCKER_DISABLED",
                    "error_message": (
                        "docker operations are disabled for this host; "
                        "operation was not executed"
                    ),
                }
            else:
                payload = self._executor.execute(cmd)

            result = self._build_result(cmd, payload)
            persisted = self._persist_with_retry(op_id, result)
            if persisted:
                self._outcomes[op_id] = result
                self._mark_seen(op_id)
            else:
                # Execution already happened: never re-execute in this
                # process, keep the intent record durable for restart, and
                # still try to deliver the real outcome now.
                logger.error(
                    "outcome for op %s could not be journaled; delivering "
                    "directly and keeping the intent record", op_id,
                )
                self._outcomes[op_id] = result
                self._mark_seen(op_id)
            if self._deliver(op_id, result):
                self._discard(op_id)
            executed_any = True
        if journal_blocked and not executed_any:
            return WorkerOutcome.TRANSIENT_ERROR
        return WorkerOutcome.EXECUTED if executed_any else WorkerOutcome.IDLE

    # ------------------------------------------------------------- internals

    def _poll_with_retry(self) -> list[JsonObject] | None:
        last_err: Exception | None = None
        for attempt in range(1, self._poll_retry + 1):
            try:
                body = self._http.poll()
                return list(body.get("commands") or [])
            except Exception as exc:
                if type(exc).__name__ == "AuthError":
                    raise
                last_err = exc
                logger.warning(
                    "poll failed (attempt %d/%d): %s", attempt, self._poll_retry, exc
                )
                if attempt < self._poll_retry:
                    self._sleep(self._retry_delay)
        logger.error("poll giving up after %d attempts: %s", self._poll_retry, last_err)
        return None

    def _flush_pending(self) -> bool:
        """Deliver each still-pending outcome, with backoff + dead-letter."""
        delivered_any = False
        now = self._monotonic()
        for op_id in list(self._outcomes):
            result = self._outcomes[op_id]
            if result.get("_intent") or result.get("_dead_letter"):
                continue  # intent reconciles on redelivery; dead-letter is terminal-local
            if self._next_delivery_at.get(op_id, 0.0) > now:
                continue  # backing off; do not hammer a failing endpoint
            if self._deliver(op_id, result):
                self._discard(op_id)
                delivered_any = True
            else:
                cycles = self._delivery_cycles.get(op_id, 0) + 1
                self._delivery_cycles[op_id] = cycles
                if cycles >= self._max_delivery_cycles:
                    dead = dict(result)
                    dead["_dead_letter"] = True
                    dead["_delivery_cycles"] = cycles
                    self._outcomes[op_id] = dead
                    self._persist_with_retry(op_id, dead)
                    logger.error(
                        "outcome for op %s dead-lettered after %d delivery "
                        "cycles; kept in journal for operator inspection",
                        op_id, cycles,
                    )
                elif cycles >= BACKOFF_AFTER_CYCLES:
                    backoff = min(
                        self._retry_delay * (2 ** (cycles - BACKOFF_AFTER_CYCLES + 1)),
                        MAX_BACKOFF_SECONDS,
                    )
                    self._next_delivery_at[op_id] = self._monotonic() + backoff
        return delivered_any

    def _reconcile_redelivery(self, op_id: str, cmd: JsonObject) -> None:
        """Resubmit the stored outcome using the newest claim generation."""
        stored = self._outcomes[op_id]
        if stored.get("_dead_letter"):
            return
        if stored.get("_intent"):
            # Crash during/just after execution: outcome is genuinely
            # unknown. Report UNKNOWN honestly; never re-execute.
            result: JsonObject = {
                "status": "UNKNOWN",
                "result": None,
                "error_code": "OUTCOME_JOURNAL_INCOMPLETE",
                "error_message": (
                    "agent restarted before the operation outcome was "
                    "recorded; execution state is unknown and the operation "
                    "was not re-executed"
                ),
            }
            if cmd.get("claim_generation") is not None:
                result["claim_generation"] = cmd["claim_generation"]
            if self._persist_with_retry(op_id, result):
                self._outcomes[op_id] = result
            if self._deliver(op_id, result):
                self._discard(op_id)
            return
        result = dict(stored)
        generation = cmd.get("claim_generation")
        if generation is not None and result.get("claim_generation") != generation:
            result["claim_generation"] = generation
            # Write-ahead again so a crash here cannot restore a stale claim.
            # If that write fails, keep the old durable record and still try
            # delivery with the fresh generation.
            if self._persist_with_retry(op_id, result):
                self._outcomes[op_id] = result
        if self._deliver(op_id, result):
            self._discard(op_id)

    @staticmethod
    def _build_result(cmd: JsonObject, payload: JsonObject) -> JsonObject:
        result = {
            "status": payload.get("status", "UNKNOWN"),
            "result": payload.get("result"),
            "error_code": payload.get("error_code"),
            "error_message": payload.get("error_message"),
        }
        # RC2 F07: echo the claim generation so a delayed result from an
        # expired claim cannot win after the operation was re-delivered.
        if cmd.get("claim_generation") is not None:
            result["claim_generation"] = cmd["claim_generation"]
        return result

    def _deliver(self, op_id: str, result: JsonObject) -> bool:
        """Bounded, idempotent submission. True once the server acknowledges."""
        # Private journal metadata never leaves the agent.
        payload = {k: v for k, v in result.items() if not k.startswith("_")}
        for attempt in range(1, self._poll_retry + 1):
            try:
                ok, detail = self._http.submit_result(op_id, payload)
            except Exception as exc:
                if type(exc).__name__ == "AuthError":
                    raise
                ok, detail = False, f"{type(exc).__name__}: {exc}"
            if ok:
                return True
            logger.warning(
                "result for op %s delivery failed (attempt %d/%d): %s",
                op_id,
                attempt,
                self._poll_retry,
                detail,
            )
            if attempt < self._poll_retry:
                self._sleep(self._retry_delay)
        logger.error(
            "result for op %s could not be delivered after %d attempts; "
            "kept in pending journal for a later cycle",
            op_id,
            self._poll_retry,
        )
        return False

    def _discard(self, op_id: str) -> None:
        try:
            self._store.remove(op_id)
        except Exception as exc:  # noqa: BLE001 - delivered outcome, journal cleanup
            logger.error(
                "delivered outcome for op %s could not be removed from "
                "journal (%s); it will reconcile idempotently",
                op_id, type(exc).__name__,
            )
            return
        self._outcomes.pop(op_id, None)
        self._delivery_cycles.pop(op_id, None)
        self._next_delivery_at.pop(op_id, None)
