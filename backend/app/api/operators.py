"""Operator auth: login/logout/me + require_operator dependency (O1 accepted).

Session tokens are 256-bit random, shown/held by the client, stored hashed.
Verification resolves the operator and enforces expiry + revocation + role.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, Request, Response
import secrets
import hashlib
import hmac
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.codes import ErrorCode
from ..core.config import get_settings
from ..core.db import get_db
from ..core.errors import ApiError
from ..core.ratelimit import audit_write_allowed, incr_metric, login_limiter
from ..core.security import (
    generate_agent_token,
    hash_session_token,
    verify_dummy_password,
    verify_operator_password,
)
from ..models import HostEvent, Operator, OperatorSession
from ..schemas import (
    LoginRequest,
    LoginResponse,
    MeResponse,
)

router = APIRouter(prefix="/api/v1/operators")

SESSION_COOKIE = "nimbusops_session"
CSRF_COOKIE = "nimbusops_csrf"


def _csrf_value(seed: str) -> str:
    settings = get_settings()
    key = settings.token_pepper or settings.enrollment_token
    if not key:
        raise ApiError(503, ErrorCode.UNAUTHORIZED, "session signing key is not configured")
    return hmac.new(key.encode(), seed.encode(), hashlib.sha256).hexdigest()


def check_csrf(request: Request) -> None:
    origin = request.headers.get("origin")
    allowed = [x.strip() for x in get_settings().browser_origins.split(",")]
    if origin and origin not in allowed:
        raise ApiError(403, ErrorCode.OPERATOR_FORBIDDEN, "untrusted browser origin")
    seed = request.cookies.get(SESSION_COOKIE) or request.cookies.get(CSRF_COOKIE, "")
    supplied = request.headers.get("x-csrf-token", "")
    if not seed or not supplied or not secrets.compare_digest(_csrf_value(seed), supplied):
        raise ApiError(403, ErrorCode.OPERATOR_FORBIDDEN, "CSRF validation failed")


def resolve_request(request: Request, db: Session, authorization: str | None):
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            check_csrf(request)
        return _resolve_session(db, "Bearer " + cookie)
    return _resolve_session(db, authorization)


def require_read(request: Request, db: Session = Depends(get_db)) -> None:
    # Anonymous probes for load balancers: liveness (/health) and the
    # readiness probe (/ready — 503 as data, see public.readiness). The
    # retired "/readiness" alias no longer exists and is no longer exempted.
    # Auth-exemption decisions use the ASGI scope path, never request.url:
    # a crafted Host header (Starlette BadHost, CVE-2026-48710) must not be
    # able to shift URL parsing so a protected path looks exempt.
    if request.scope.get("path") in ("/api/v1/health", "/api/v1/ready"):
        return
    # HEAD returns the same headers as GET and must not bypass auth.
    if request.method in ("GET", "HEAD"):
        resolve_request(request, db, request.headers.get("authorization"))


# -------------------------------------------------------------------------
# Login rate limiting — per (username, IP) + per-IP ceiling (in-memory).
#
# Keying by (username, IP) instead of username alone means an attacker
# cannot lock a victim out from another address; the per-IP ceiling still
# bounds credential stuffing from one source. Distributed attacks across
# many IPs are bounded only by password strength + audit (documented
# limitation). In-memory = per-process; multi-worker needs shared state.
# -------------------------------------------------------------------------


def _client_ip(request: Request | None) -> str:
    if request is not None and request.client is not None:
        return request.client.host or "unknown"
    return "unknown"


def _check_login_rate(username: str, ip: str) -> None:
    """Raise 429 when this (username, IP) or the IP exceeded its budget."""
    settings = get_settings()
    window = settings.login_rate_limit_window_seconds
    user_ok = login_limiter.allow(
        f"login:user:{username.lower()}:{ip}",
        settings.login_rate_limit_attempts, window)
    ip_ok = login_limiter.allow(
        f"login:ip:{ip}", settings.login_rate_limit_ip_attempts, window)
    if not (user_ok and ip_ok):
        # Generic body: identical for known/unknown usernames so the limit
        # response is not a username-existence oracle.
        raise ApiError(429, ErrorCode.RATE_LIMITED,
                       "too many login attempts; retry later")


def _reset_login_rate(username: str, ip: str) -> None:
    """Clear the (username, IP) failure window after a successful login."""
    login_limiter.reset(f"login:user:{username.lower()}:{ip}")


def _audit_login(db: Session, username: str, ip: str, success: bool) -> None:
    """Persist login audit (no secrets); failures are anti-flood sampled."""
    if not success and not audit_write_allowed(f"login-fail:{username.lower()}:{ip}"):
        incr_metric("login_failures_suppressed")
        return
    db.add(HostEvent(
        host_id=None,
        event="OPERATOR_LOGIN_OK" if success else "OPERATOR_LOGIN_FAIL",
        actor=username[:64],
        detail=f"ip={ip}",
    ))
    db.commit()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    """Normalize DB-provided (possibly naive) datetimes to aware UTC (SQLite)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_session(db: Session, token: str | None) -> tuple[Operator, OperatorSession]:
    """Validate a bearer session token; return (operator, session)."""
    if not token or not token.startswith("Bearer "):
        raise ApiError(401, ErrorCode.OPERATOR_AUTH_REQUIRED, "operator authentication required")
    token = token.removeprefix("Bearer ").strip()
    if not token:
        raise ApiError(401, ErrorCode.OPERATOR_AUTH_REQUIRED, "operator authentication required")
    sess = db.scalar(select(OperatorSession).where(OperatorSession.token_hash == hash_session_token(token)))
    if sess is None:
        raise ApiError(401, ErrorCode.OPERATOR_AUTH_REQUIRED, "invalid or expired operator session")
    now = _now()
    if sess.revoked_at is not None or _as_utc(sess.expires_at) <= now:
        raise ApiError(401, ErrorCode.OPERATOR_AUTH_REQUIRED, "invalid or expired operator session")
    # Idle timeout: last activity (legacy rows: creation time) must be fresh.
    last_activity = _as_utc(getattr(sess, "last_seen_at", None) or sess.created_at)
    idle_limit = get_settings().operator_session_idle_seconds
    if (now - last_activity).total_seconds() > idle_limit:
        sess.revoked_at = now
        db.commit()
        raise ApiError(401, ErrorCode.OPERATOR_AUTH_REQUIRED, "operator session idle timeout")
    if (now - last_activity).total_seconds() > 60:
        sess.last_seen_at = now
        db.commit()
    op = db.get(Operator, sess.operator_id)
    if op is None:
        raise ApiError(401, ErrorCode.OPERATOR_AUTH_REQUIRED, "invalid or expired operator session")
    return op, sess


def require_operator(role: str | None = None):
    """FastAPI dependency factory: operator auth, optionally role-gated (O1)."""

    def _dep(
        request: Request,
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ) -> Operator:
        op, _sess = resolve_request(request, db, authorization)
        if role is not None and op.role != role:
            raise ApiError(403, ErrorCode.OPERATOR_FORBIDDEN, f"operator role {op.role!r} may not perform this action")
        return op

    return _dep


@router.post("/login", response_model=LoginResponse)
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)) -> LoginResponse:
    ip = _client_ip(request)
    # Rate limit BEFORE any credential work, so it applies to unknown
    # usernames too (no enumeration, no brute force).
    _check_login_rate(req.username, ip)
    op = db.scalar(select(Operator).where(Operator.username == req.username))
    if op is None:
        # Burn the same KDF work as a real verify (timing anti-enumeration).
        verify_dummy_password(req.password)
        _audit_login(db, req.username, ip, success=False)
        incr_metric("login_failures")
        raise ApiError(401, ErrorCode.UNAUTHORIZED, "invalid credentials")
    if not verify_operator_password(req.password, op.password_hash):
        _audit_login(db, req.username, ip, success=False)
        incr_metric("login_failures")
        raise ApiError(401, ErrorCode.UNAUTHORIZED, "invalid credentials")
    _reset_login_rate(req.username, ip)
    _audit_login(db, req.username, ip, success=True)
    incr_metric("login_successes")
    settings = get_settings()
    token = generate_agent_token()  # 256-bit, url-safe (same entropy standard)
    now = _now()
    expires = now + timedelta(seconds=settings.operator_session_ttl_seconds)
    sess = OperatorSession(operator_id=op.id, token_hash=hash_session_token(token), created_at=now, expires_at=expires, last_seen_at=now)
    db.add(sess)
    db.commit()
    return LoginResponse(session_token=token, operator_id=op.id, role=op.role, expires_at=expires)


def legacy_cookie_guard(request: Request) -> None:
    if request.cookies.get(SESSION_COOKIE):
        check_csrf(request)


@router.post("/logout", dependencies=[Depends(legacy_cookie_guard)])
def logout(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """Invalidate the presented session. Idempotent: unknown/already-revoked → 200."""
    if authorization:
        token = authorization.removeprefix("Bearer ").strip()
        sess = db.scalar(select(OperatorSession).where(OperatorSession.token_hash == hash_session_token(token)))
        if sess is not None and sess.revoked_at is None:
            sess.revoked_at = _now()
            db.commit()
    return {"status": "ok"}


@router.get("/me", response_model=MeResponse)
def me(op: Operator = Depends(require_operator())) -> MeResponse:
    return MeResponse(operator_id=op.id, username=op.username, role=op.role)


@router.get("/session/csrf")
def browser_csrf(request: Request, response: Response) -> dict:
    seed = request.cookies.get(SESSION_COOKIE) or request.cookies.get(CSRF_COOKIE) or generate_agent_token()
    if not request.cookies.get(SESSION_COOKIE):
        response.set_cookie(CSRF_COOKIE, seed, httponly=True, secure=get_settings().session_cookie_secure, samesite="strict", path="/api/v1", max_age=3600)
    response.headers["Cache-Control"] = "no-store"
    return {"csrf_token": _csrf_value(seed)}


@router.post("/session/login")
def browser_login(req: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    check_csrf(request)
    # Reuse the established password/rate-limit/session implementation.
    result = login(req, request, db)
    old = request.cookies.get(SESSION_COOKIE)
    if old:
        previous = db.scalar(select(OperatorSession).where(OperatorSession.token_hash == hash_session_token(old)))
        if previous:
            previous.revoked_at = _now()
            db.commit()
    response.set_cookie(SESSION_COOKIE, result.session_token, httponly=True, secure=get_settings().session_cookie_secure, samesite="strict", path="/api/v1", max_age=get_settings().operator_session_ttl_seconds)
    response.headers["Cache-Control"] = "no-store"
    return {"role": result.role, "expires_at": result.expires_at, "csrf_token": _csrf_value(result.session_token)}


@router.post("/session/logout")
def browser_logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    check_csrf(request)
    logout("Bearer " + request.cookies.get(SESSION_COOKIE, ""), db)
    response.delete_cookie(SESSION_COOKIE, path="/api/v1")
    response.delete_cookie(CSRF_COOKIE, path="/api/v1")
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}
