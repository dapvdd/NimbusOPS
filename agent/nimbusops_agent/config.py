"""Agent configuration with validation.

Identity is stable: on first run the agent generates/persists host_id and
enrollment proceeds; afterwards the stored identity is reused. Identity
file is written with restrictive permissions (0600 on POSIX).
"""

from __future__ import annotations

import ipaddress
import json
import logging
import math
import os
import pathlib
import platform
import re
import subprocess
import sys
import tempfile
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timezone

import psutil

from . import __version__

DEFAULT_SERVER_URL = "http://127.0.0.1:8000"
DEFAULT_INTERVAL = 30.0
MIN_INTERVAL = 5.0
MAX_INTERVAL = 3600.0

logger = logging.getLogger("nimbusops.agent.config")

_HOSTNAME_RE = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)


def is_loopback_host(hostname: str) -> bool:
    """True only for localhost / loopback IPs (never for DNS names that
    merely resolve to loopback -- the agent must not trust DNS here)."""
    host = (hostname or "").strip().lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_server_url(server_url: str, *, allow_insecure_http: bool = False,
                        ca_bundle: str | None = None) -> None:
    """Fail closed on plaintext control-plane traffic.

    Audit fix: plain HTTP to a non-loopback host used to be accepted
    silently, exposing the agent token and every command/result. Now:
    - https:// anywhere: OK.
    - http:// loopback (127.0.0.0/8, ::1, localhost): OK (local stack).
    - http:// non-loopback: rejected unless the operator explicitly opted
      in (NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP=true / --allow-insecure-http),
      which logs a loud warning. Dev/private-tunnel use only.
    - ca_bundle + http:// is always rejected: a CA bundle with plaintext
      HTTP was previously ignored silently, giving false confidence.
    """
    if not isinstance(server_url, str) or not server_url.strip():
        raise ConfigError("server_url is required")
    parsed = urllib.parse.urlparse(server_url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ConfigError(f"server_url must be http(s): {server_url!r}")
    if not parsed.hostname:
        raise ConfigError(f"server_url must include a host: {server_url!r}")
    if parsed.username or parsed.password:
        raise ConfigError("server_url must not embed credentials")
    if parsed.fragment:
        raise ConfigError("server_url must not include a fragment")
    try:
        _ = parsed.port  # raises ValueError for out-of-range/invalid ports
    except ValueError as exc:
        raise ConfigError(f"server_url has an invalid port: {server_url!r}") from exc
    if parsed.scheme == "http":
        if ca_bundle is not None:
            raise ConfigError(
                "ca_bundle requires an https:// server_url; refusing to "
                "silently ignore TLS trust settings over plain HTTP"
            )
        if not is_loopback_host(parsed.hostname):
            if not allow_insecure_http:
                raise ConfigError(
                    "refusing plain HTTP to non-loopback server_url "
                    f"{server_url!r}: use https:// (or a secure tunnel), or "
                    "explicitly opt in for development with "
                    "NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP=true"
                )
            logger.warning(
                "INSECURE: plain HTTP to non-loopback %s explicitly allowed "
                "by operator opt-in; agent token and commands are exposed "
                "on the network path -- development/private tunnel only",
                server_url,
            )
            print(
                "nimbusops-agent: WARNING: plain HTTP to non-loopback "
                f"{server_url} explicitly allowed; credentials are exposed "
                "on the network path (development only)",
                file=sys.stderr,
            )


class ConfigError(ValueError):
    """Raised when agent configuration is invalid; prevents startup."""


@dataclass
class Config:
    server_url: str
    enrollment_token: str
    # RC2 F01: explicit secure enrollment mode. Exactly one credential may be
    # supplied for a host with no stored identity. The bootstrap token is
    # normally supplied via env/file, never as a command-line argument.
    bootstrap_token: str = ""
    interval: float = DEFAULT_INTERVAL
    state_file: pathlib.Path = field(
        default_factory=lambda: pathlib.Path.home() / ".nimbusops" / "agent.json"
    )
    once: bool = False
    telemetry_only: bool = False
    # S4-3: operator-set classification hint. None by default (field omitted
    # from the enroll payload); validated against the server-side literal.
    environment: str | None = None
    hostname: str | None = None
    ca_bundle: str | None = None
    # Explicit dev-only opt-in for plain HTTP to a non-loopback host.
    # Default False: such URLs are rejected (see validate_server_url).
    allow_insecure_http: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.allow_insecure_http, bool):
            raise ConfigError("allow_insecure_http must be a boolean")
        validate_server_url(
            self.server_url,
            allow_insecure_http=self.allow_insecure_http,
            ca_bundle=self.ca_bundle,
        )
        self.server_url = self.server_url.strip().rstrip("/")
        if self.ca_bundle is not None:
            from .tls import custom_ca_context
            try:
                custom_ca_context(self.ca_bundle)
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc
        if self.hostname is not None:
            if (
                not isinstance(self.hostname, str)
                or len(self.hostname) > 253
                or not _HOSTNAME_RE.match(self.hostname)
            ):
                raise ConfigError(f"hostname is not a valid host name: {self.hostname!r}")
        # state_file must name a file (not a directory / empty path); its
        # parent, when it exists, must be a directory.
        state_path = pathlib.Path(self.state_file)
        if not str(state_path).strip() or str(state_path) in (".", ".."):
            raise ConfigError("state_file must be a file path")
        if state_path.exists() and state_path.is_dir():
            raise ConfigError(f"state_file is a directory: {state_path}")
        if state_path.parent.exists() and not state_path.parent.is_dir():
            raise ConfigError(f"state_file parent is not a directory: {state_path.parent}")
        self.state_file = state_path
        if self.enrollment_token and self.bootstrap_token:
            raise ConfigError(
                "provide exactly one of enrollment_token or bootstrap_token"
            )
        if self.environment is not None and self.environment not in ("PRIVATE", "PUBLIC-CLOUD"):
            raise ConfigError(
                f"environment must be PRIVATE or PUBLIC-CLOUD: {self.environment!r}"
            )
        # Enrollment credentials are only needed for *fresh* enrollment. A
        # re-running agent with a persisted identity must start without one.
        if not (self.enrollment_token or self.bootstrap_token):
            if not load_identity(pathlib.Path(self.state_file)):
                raise ConfigError(
                    "enrollment_token or bootstrap_token is required when no stored identity exists "
                    "(never hardcode a default)"
                )
        if (
            isinstance(self.interval, bool)
            or not isinstance(self.interval, (int, float))
            or not math.isfinite(float(self.interval))
            or not (MIN_INTERVAL <= float(self.interval) <= MAX_INTERVAL)
        ):
            raise ConfigError(f"interval must be within [{MIN_INTERVAL}, {MAX_INTERVAL}] s")
        self.interval = float(self.interval)

    @property
    def enrollment_mode(self) -> str:
        """Explicit mode: 'bootstrap', 'legacy', or 'identity' (stored)."""
        if self.bootstrap_token:
            return "bootstrap"
        if self.enrollment_token:
            return "legacy"
        return "identity"


@dataclass
class Identity:
    host_id: str
    agent_token: str

    def to_json(self) -> str:
        return json.dumps({"host_id": self.host_id, "agent_token": self.agent_token}, indent=2)

    @classmethod
    def from_json(cls, text: str) -> "Identity":
        data = json.loads(text)
        if not isinstance(data, dict) or not data.get("host_id") or not data.get("agent_token"):
            raise ValueError("identity file is missing host_id or agent_token")
        return cls(host_id=data["host_id"], agent_token=data["agent_token"])


def _restrict_permissions(path: pathlib.Path) -> None:
    """Best-effort owner-only access for the identity file.

    POSIX: mode 0600. Windows: remove inherited ACEs and grant the current
    user only (explicit ACL handling; os.chmod does not express this).
    Failures are swallowed: identity usability must not depend on ACL tooling,
    and the caller has already restricted the temp file before writing.
    """
    if os.name == "nt":
        user = os.environ.get("USERNAME")
        if not user:
            return
        try:
            subprocess.run(
                ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                capture_output=True,
                timeout=10,
                check=False,
                shell=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        return
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def save_identity(path: pathlib.Path, identity: Identity) -> None:
    """Atomically persist identity with owner-only permissions.

    RC2 F14: the bytes are written to a uniquely named temp file in the same
    directory (created 0600 on POSIX before any write), fsync'd, then replaced
    over the target. A crash or write failure therefore leaves either the old
    valid identity or the new one — never a truncated file. On Windows the ACL
    is restricted explicitly after the replace.
    """
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = identity.to_json().encode("utf-8")

    fd, tmp_name = tempfile.mkstemp(prefix=".agent-", suffix=".tmp", dir=str(path.parent))
    tmp = pathlib.Path(tmp_name)
    try:
        # Restrict before writing any credential bytes.
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError, NotImplementedError):
            pass
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        _restrict_permissions(path)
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


def load_identity(path: pathlib.Path) -> Identity | None:
    try:
        return Identity.from_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"nimbusops-agent: corrupt identity file {path}: {exc}", file=sys.stderr)
        return None


def backup_identity(state_path: pathlib.Path, prefix: str = "agent.json.pre-reenroll-") -> pathlib.Path | None:
    """Create a 0600 backup of state_path if it exists."""
    state_path = pathlib.Path(state_path)
    if not state_path.is_file():
        return None
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    backup_path = state_path.parent / f"{prefix}{ts}"
    data = state_path.read_bytes()
    fd, tmp_name = tempfile.mkstemp(prefix=".bak-", suffix=".tmp", dir=str(state_path.parent))
    tmp = pathlib.Path(tmp_name)
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError, NotImplementedError):
            pass
        with os.fdopen(fd, "wb") as h:
            h.write(data)
            h.flush()
            os.fsync(h.fileno())
        os.replace(tmp, backup_path)
        _restrict_permissions(backup_path)
        return backup_path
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


def restore_backup(state_path: pathlib.Path, backup_path: pathlib.Path) -> None:
    """Restore state_path from backup_path (copies to target so backup remains)."""
    if backup_path.is_file():
        state_path = pathlib.Path(state_path)
        data = backup_path.read_bytes()
        fd, tmp_name = tempfile.mkstemp(prefix=".rst-", suffix=".tmp", dir=str(state_path.parent))
        tmp = pathlib.Path(tmp_name)
        try:
            try:
                os.fchmod(fd, 0o600)
            except (AttributeError, OSError, NotImplementedError):
                pass
            with os.fdopen(fd, "wb") as h:
                h.write(data)
                h.flush()
                os.fsync(h.fileno())
            os.replace(tmp, state_path)
            _restrict_permissions(state_path)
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


def delete_identity(path: pathlib.Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def collect_host_info(cfg: Config | None = None) -> dict:
    """Genuine host metadata from psutil/platform (no fabrication).

    S4-3: when the operator set NIMBUSOPS_AGENT_ENVIRONMENT (Config.environment),
    the value rides along in the enroll payload — explicit operator input, never
    an auto-detected trust decision.
    """
    vm = psutil.virtual_memory()
    info: dict = {
        "agent_version": __version__,
        "platform": platform.system(),
        "platform_release": platform.release(),
        "cpu_cores": psutil.cpu_count(logical=True),
        "total_memory_bytes": vm.total,
        "boot_time": None,  # Filled by collect_telemetry's psutil.boot_time().
    }
    if cfg is not None:
        # Report the mode this process actually runs in, so the host detail
        # is correct from enrollment — not only after the first heartbeat.
        info["agent_mode"] = "telemetry-only" if cfg.telemetry_only else "executor"
        if cfg.environment is not None:
            info["environment"] = cfg.environment
    return info
