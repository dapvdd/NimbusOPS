"""Application configuration.

Values come from environment variables (optionally via a local .env file).
No secret has a default: an empty enrollment token disables the legacy
enrollment path outright rather than silently permitting registration.

Secure defaults (audit fixes): enrollment defaults to ``bootstrap`` (the
legacy shared-token path only runs when explicitly configured), API docs are
off unless explicitly enabled, and in bootstrap mode a dedicated token
pepper is mandatory so agent/session/CSRF keying is never coupled to the
(shared, rotatable) enrollment token.
"""

import math
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_LENGTH = 32

# backend/.env, resolved from this file's location (backend/app/core/) rather
# than the process working directory, so entry points run from the repo root
# (e.g. backend.scripts.create_operator) read the same config as a server
# started from backend/.
BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

# Obvious copy-paste placeholders (e.g. from backend/.env.example). Some are
# long and varied enough to pass the entropy check, so reject them by name.
_PLACEHOLDER_SECRET_PREFIXES = (
    "replace-with",
    "replace_with",
    "change-me",
    "change_me",
    "changeme",
    "your-",
    "your_",
    "placeholder",
    "example-",
    "example_",
    "generate-unique",
    "generate_unique",
    "@generate",
)


def _is_placeholder_secret(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized.startswith("<") and normalized.endswith(">"):
        return True
    return "placeholder" in normalized or normalized.startswith(
        _PLACEHOLDER_SECRET_PREFIXES
    )


def secret_entropy_ok(value: str) -> bool:
    """Reject weak shared secrets: length, alphabet spread, Shannon entropy.

    A 32+ char token drawn from a small alphabet (e.g. all ``a`` or a short
    repeated word) is still guessable, so all three checks must pass.
    """
    if len(value) < MIN_SECRET_LENGTH:
        return False
    counts = Counter(value)
    if len(counts) < 12:
        return False
    entropy_per_char = -sum(
        (n / len(value)) * math.log2(n / len(value)) for n in counts.values()
    )
    return entropy_per_char * len(value) >= 128


class Settings(BaseSettings):
    # Read backend/.env (by path, independent of cwd) first, then a .env in
    # the current working directory. pydantic-settings merges dotenv files
    # in order, so a cwd .env overrides backend/.env key by key, missing
    # files are skipped, and real environment variables override both.
    # hide_input_in_errors: a rejected pepper/enrollment token must not be
    # echoed back in the startup validation traceback.
    model_config = SettingsConfigDict(
        env_file=(BACKEND_ENV_FILE, ".env"),
        env_prefix="NIMBUSOPS_",
        extra="ignore",
        hide_input_in_errors=True,
    )

    # Canonical enrollment profile (RC2 F01/F08):
    #   bootstrap - secure default: only single-use, hostname-scoped,
    #               operator-issued bootstrap tokens enroll
    #   legacy    - shared enrollment_token accepted for NEW hosts only
    #               (explicit opt-in; token must pass the entropy check)
    #   disabled  - no enrollment of any kind
    enrollment_mode: Literal["legacy", "bootstrap", "disabled"] = "bootstrap"

    # Shared secret presented by operators when enrolling a new agent via the
    # legacy path. Empty/absent => that path returns 503.
    enrollment_token: str = ""

    # SQLite database URL. Relative paths resolve against the backend/ dir.
    database_url: str = "sqlite:///./nimbusops.db"

    # Host status thresholds in seconds.
    stale_threshold_seconds: int = Field(default=90, ge=1, le=86400)
    offline_threshold_seconds: int = Field(default=600, ge=2, le=604800)

    # Telemetry rows retained per host (bounded retention).
    telemetry_retention_rows: int = Field(default=1440, ge=10, le=100000)

    # Comma-separated browser origins allowed by CORS. "*" is rejected.
    cors_origins: str = "http://localhost:5173"

    # Pepper mixed into stored agent/session/bootstrap token hashes and the
    # CSRF key. REQUIRED in bootstrap mode (>=32 random chars; placeholder
    # and low-entropy values are rejected at startup); in legacy mode it
    # falls back to the enrollment token for backward compatibility only.
    # WARNING: changing the pepper invalidates existing agent/session/
    # bootstrap token hashes — set it once and keep it stable.
    token_pepper: str = ""

    # Operator session TTL + idle timeout in seconds.
    operator_session_ttl_seconds: int = Field(default=43200, ge=300, le=604800)
    operator_session_idle_seconds: int = Field(default=1800, ge=60, le=86400)
    session_cookie_secure: bool = True
    # Exact browser origins allowed to send cookie-authenticated mutations.
    browser_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Grace period for rotated agent credentials.
    credential_rotation_grace_seconds: int = Field(default=300, ge=0, le=3600)

    # Claim timeout for RUNNING operations.
    op_claim_timeout_seconds: int = Field(default=600, ge=30, le=86400)

    # Default TTL for operator-issued bootstrap tokens (max 3600).
    bootstrap_token_ttl_seconds: int = Field(default=600, ge=30, le=3600)

    # Login rate limiting: per (username, IP) plus a per-IP ceiling, so an
    # attacker cannot lock a victim out from a different address.
    login_rate_limit_attempts: int = Field(default=5, ge=1, le=100)
    login_rate_limit_window_seconds: int = Field(default=300, ge=10, le=86400)
    login_rate_limit_ip_attempts: int = Field(default=20, ge=1, le=1000)

    # Enrollment rate limiting (anonymous endpoint): per-IP + global.
    enrollment_rate_limit_attempts: int = Field(default=60, ge=1, le=1000)
    enrollment_rate_limit_window_seconds: int = Field(default=300, ge=10, le=86400)
    enrollment_rate_limit_global_attempts: int = Field(default=100, ge=1, le=100000)

    # API docs (/api/docs, /api/openapi.json): off by default; enable only
    # for local development via NIMBUSOPS_DOCS_ENABLED=true.
    docs_enabled: bool = False

    # Maximum request body size (bytes); larger requests get 413.
    max_request_body_bytes: int = Field(default=1048576, ge=1024, le=67108864)

    # Retention pruning (days). Active rows are never pruned.
    audit_retention_days: int = Field(default=90, ge=1, le=3650)
    session_retention_days: int = Field(default=30, ge=1, le=3650)
    operation_retention_days: int = Field(default=90, ge=1, le=3650)

    @model_validator(mode="after")
    def _validate(self) -> "Settings":
        if self.offline_threshold_seconds <= self.stale_threshold_seconds:
            raise ValueError(
                "NIMBUSOPS_OFFLINE_THRESHOLD_SECONDS must exceed "
                "NIMBUSOPS_STALE_THRESHOLD_SECONDS"
            )
        if self.operator_session_idle_seconds > self.operator_session_ttl_seconds:
            raise ValueError(
                "NIMBUSOPS_OPERATOR_SESSION_IDLE_SECONDS must not exceed the session TTL"
            )
        if self.token_pepper and _is_placeholder_secret(self.token_pepper):
            raise ValueError(
                "NIMBUSOPS_TOKEN_PEPPER is still set to a placeholder value "
                "(e.g. copied from backend/.env.example); generate a real "
                "pepper (e.g. `openssl rand -hex 32`) and set "
                "NIMBUSOPS_TOKEN_PEPPER to it. Keep it stable: changing it "
                "later invalidates existing agent/session token hashes."
            )
        if self.enrollment_mode == "bootstrap" and len(self.token_pepper) < MIN_SECRET_LENGTH:
            raise ValueError(
                "NIMBUSOPS_TOKEN_PEPPER is required (>=32 chars) in bootstrap "
                "enrollment mode; refusing to couple token hashing/CSRF to the "
                "enrollment token. Generate one (e.g. `openssl rand -hex 32`) "
                "and set a stable pepper (changing it later invalidates "
                "existing agent/session token hashes)."
            )
        if self.enrollment_mode == "bootstrap" and not secret_entropy_ok(
            self.token_pepper
        ):
            raise ValueError(
                "NIMBUSOPS_TOKEN_PEPPER is too weak for bootstrap mode: use "
                ">=32 random characters (e.g. `openssl rand -hex 32`). Set it "
                "once and keep it stable (changing it later invalidates "
                "existing agent/session token hashes)."
            )
        if (
            self.enrollment_mode == "legacy"
            and self.enrollment_token
            and not secret_entropy_ok(self.enrollment_token)
        ):
            raise ValueError(
                "NIMBUSOPS_ENROLLMENT_TOKEN is too weak for legacy mode: use "
                ">=32 random characters (e.g. `openssl rand -hex 32`)."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
