"""FastAPI application factory and ASGI entrypoint.

Run locally (from backend/):
    ..\\.venv\\Scripts\\python -m uvicorn app.main:app --reload --port 8000
"""

from contextlib import asynccontextmanager
import json
import logging
import time

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware

from .api import agents, applications, bootstrap_tokens, host_lifecycle, operators, public, provisioning
from .core.config import get_settings
from .core.db import create_all, session_scope
from .core.errors import install_error_handlers
from .version import VERSION

class _JsonFormatter(logging.Formatter):
    """Structured JSON logs: one object per line, no secrets by design
    (callers log ids/statuses, never tokens or passwords)."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


_handler = logging.StreamHandler()
_handler.setFormatter(_JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[_handler], force=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    create_all()
    # Phase 3B: bring the DB to the current shape (additive-only, idempotent).
    from .core.migrations import upgrade_phase3b

    upgrade_phase3b()
    # Sprint 5: additive zero-touch provisioning schema. Must run AFTER phase3b
    # so revocation_revision column is present when host-row migrations run.
    from .core.migrations import run_sprint5_migrations

    run_sprint5_migrations()
    # Seed the approved deployment-template catalog (idempotent).
    from .services.deployments import seed_templates

    with session_scope() as db:
        seed_templates(db)

    # Phase 3B (threat I4): periodic claim-timeout reconciler.
    import asyncio

    from .core.config import get_settings
    from .services.deployments import reconcile_timed_out_ops

    async def _reconcile_loop() -> None:
        interval = max(30, min(300, get_settings().op_claim_timeout_seconds // 4))
        passes = 0
        while True:
            await asyncio.sleep(interval)
            try:
                reconcile_timed_out_ops()
            except Exception:  # noqa: BLE001 — reconciler must never kill the app
                logging.getLogger("nimbusops.recovery").exception("reconcile pass failed")
            passes += 1
            # Retention pruning roughly hourly (never active rows).
            if passes * interval >= 3600:
                passes = 0
                try:
                    from .services.retention import prune_old_records

                    with session_scope() as db:
                        prune_old_records(db)
                except Exception:  # noqa: BLE001
                    logging.getLogger("nimbusops.retention").exception("prune pass failed")

    task = asyncio.create_task(_reconcile_loop())
    try:
        yield
    finally:
        task.cancel()


class _BodyLimitMiddleware:
    """Reject oversized request bodies with 413 before routing/parsing.

    Counts actual streamed bytes (Content-Length alone is not trusted).
    """

    def __init__(self, app, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        declared = headers.get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > self.max_bytes:
                    await self._reject(send)
                    return
            except ValueError:
                pass
        received = 0
        too_large = False

        async def counting_receive():
            nonlocal received, too_large
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body") or b"")
                if received > self.max_bytes:
                    too_large = True
            return message

        # Buffer the body so an oversized payload is rejected with 413
        # instead of reaching a handler; bodies are capped, so this is
        # bounded by max_bytes + one chunk.
        body_parts: list[bytes] = []
        while True:
            message = await counting_receive()
            if message.get("type") == "http.request":
                body_parts.append(message.get("body") or b"")
                if too_large:
                    await self._reject(send)
                    return
                if not message.get("more_body"):
                    break
            else:
                break
        body = b"".join(body_parts)
        sent = False

        async def replay_receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)

    async def _reject(self, send) -> None:
        from .core.ratelimit import incr_metric

        incr_metric("requests_body_too_large")
        payload = json.dumps(
            {"error": {"code": "PAYLOAD_TOO_LARGE", "message": "request body too large"}}
        ).encode()
        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode()),
                (b"cache-control", b"no-store"),
                (b"x-content-type-options", b"nosniff"),
                (b"x-frame-options", b"DENY"),
                (b"referrer-policy", b"no-referrer"),
            ],
        })
        await send({"type": "http.response.body", "body": payload})


class _RequestLogMiddleware:
    """Structured request log + counters (method, scope path, status, ms).

    Query strings and headers are never logged (no secret leakage).
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        from .core.ratelimit import incr_metric

        start = time.monotonic()
        status = 0

        async def capturing_send(message):
            nonlocal status
            if message.get("type") == "http.response.start":
                status = message.get("status", 0)
            await send(message)

        await self.app(scope, receive, capturing_send)
        duration_ms = round((time.monotonic() - start) * 1000, 1)
        incr_metric("http_requests_total")
        incr_metric(f"http_responses_{status // 100}xx")
        logging.getLogger("nimbusops.http").info(
            "http_request method=%s path=%s status=%d duration_ms=%s",
            scope.get("method"), scope.get("path"), status, duration_ms,
        )


def create_app() -> FastAPI:
    settings = get_settings()

    raw_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if "*" in raw_origins:
        raise RuntimeError("NIMBUSOPS_CORS_ORIGINS must not contain '*'; list explicit origins.")

    # Docs/OpenAPI are anonymous surface: off by default, local-dev opt-in
    # via NIMBUSOPS_DOCS_ENABLED=true.
    app = FastAPI(
        title="NimbusOps Control Server",
        version=VERSION,
        docs_url="/api/docs" if settings.docs_enabled else None,
        openapi_url="/api/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
    )
    app.include_router(provisioning.router)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=raw_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Authorization", "X-Host-Id"],
    )

    # Phase 6: security headers on every response (middleware, so errors and
    # docs are covered too). CSP is scoped tightly enough for the API + the
    # self-hosted Swagger docs.
    @app.middleware("http")
    async def _security_headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'"
        )
        return response

    app.add_middleware(_BodyLimitMiddleware, max_bytes=settings.max_request_body_bytes)
    app.add_middleware(_RequestLogMiddleware)

    install_error_handlers(app)
    app.include_router(public.router, dependencies=[Depends(operators.require_read)])
    app.include_router(agents.router)
    app.include_router(applications.router, dependencies=[Depends(operators.require_read)])
    app.include_router(operators.router)
    app.include_router(bootstrap_tokens.router)
    app.include_router(host_lifecycle.router)

    return app


app = create_app()
