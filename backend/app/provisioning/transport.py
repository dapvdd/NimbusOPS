"""Dynamic reverse-tunnel specs derived from authorized SSH targets.

Specs are written to a JSON sidecar next to NIMBUSOPS_SSH_TARGETS_FILE.
tunnels.ps1 loads them at runtime; builtin names cannot be overridden.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .ssh import Target
from .trust import push_probe_ca  # re-exported for patch seams

BUILTIN_TUNNEL_NAMES = frozenset({"reverse-28443", "local-53077", "reverse-28443-demo2"})
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
_DEFAULT_REMOTE_PORT = 28443
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class TunnelSpec:
    name: str
    destination: str
    identity_file: str
    known_hosts: str
    port: int = 22
    remote_port: int = _DEFAULT_REMOTE_PORT
    local_port: int = _DEFAULT_REMOTE_PORT

    def __post_init__(self) -> None:
        if not _NAME_RE.match(self.name):
            raise ValueError("INVALID_TUNNEL_NAME")
        if self.name in BUILTIN_TUNNEL_NAMES:
            raise ValueError("BUILTIN_TUNNEL_NAME_RESERVED")
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+@[0-9A-Fa-f:.]+", self.destination):
            raise ValueError("INVALID_TUNNEL_DESTINATION")
        for value in (self.identity_file, self.known_hosts):
            absolute = value.startswith("/") or re.fullmatch(r"[A-Za-z]:[\\/][^\r\n\x00]+", value)
            if not absolute or any(c in value for c in "\r\n\x00"):
                raise ValueError("INVALID_TUNNEL_PATH")
        for value in (self.port, self.remote_port, self.local_port):
            if not 1 <= value <= 65535:
                raise ValueError("INVALID_TUNNEL_PORT")


def tunnel_name(target: Target) -> str:
    instance = target.instance or re.sub(r"[^a-z0-9-]", "-", target.hostname.lower()).strip("-")[:24]
    if not instance:
        instance = target.id[:8]
    name = f"reverse-{_DEFAULT_REMOTE_PORT}-{instance}"
    if not _NAME_RE.match(name):
        raise ValueError("INVALID_TUNNEL_NAME")
    return name


def build_tunnel_spec(target: Target, profile: dict[str, str]) -> TunnelSpec:
    return TunnelSpec(
        name=tunnel_name(target),
        destination=f"{target.username}@{target.address}",
        identity_file=profile["identity_file"],
        known_hosts=profile["known_hosts"],
        port=target.port,
    )


def specs_path() -> Path:
    configured = os.environ.get("NIMBUSOPS_SSH_TARGETS_FILE")
    if not configured:
        raise ValueError("TARGET_REGISTRATION_NOT_CONFIGURED")
    return Path(configured).with_name("tunnel-specs.json")


def load_tunnel_specs(path: Path | None = None) -> dict[str, TunnelSpec]:
    path = path or specs_path()
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("TUNNEL_SPECS_INVALID")
    specs: dict[str, TunnelSpec] = {}
    for name, value in data.items():
        if not isinstance(value, dict):
            raise ValueError("TUNNEL_SPECS_INVALID")
        spec = TunnelSpec(**{**value, "name": name})
        specs[name] = spec
    return specs


def _atomic_write(path: Path, data: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".tunnel-specs-", delete=False) as stream:
            temporary = stream.name
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary:
            Path(temporary).unlink(missing_ok=True)


def write_tunnel_spec(spec: TunnelSpec, path: Path | None = None) -> Path:
    path = path or specs_path()
    if spec.name in BUILTIN_TUNNEL_NAMES:
        raise ValueError("BUILTIN_TUNNEL_NAME_RESERVED")
    existing = load_tunnel_specs(path) if path.exists() else {}
    existing[spec.name] = spec
    data = {name: asdict(item) for name, item in sorted(existing.items())}
    _atomic_write(path, data)
    return path


def tunnels_script() -> Path:
    configured = os.environ.get("NIMBUSOPS_TUNNELS_SCRIPT")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[3] / "scripts" / "p0" / "tunnels.ps1"


def start_tunnel(name: str, spec_path: Path | None = None, *, run=None) -> str:
    script = tunnels_script()
    argv = ["powershell", "-NoProfile", "-NonInteractive", "-File", str(script), "-Action", "start"]
    if name:
        argv += ["-Name", name]
    # The script reads the sidecar from its own environment; pass the path of the
    # spec we actually wrote instead of relying on the operator's default.
    env = dict(os.environ)
    if spec_path is not None:
        env["NIMBUSOPS_TUNNEL_SPECS_FILE"] = str(spec_path)
    runner = run or (lambda a, **k: subprocess.run(a, capture_output=True, text=True,
                                                   timeout=120, check=False, creationflags=_NO_WINDOW, **k))
    proc = runner(argv, env=env)
    out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        raise RuntimeError(out or f"TUNNEL_START_FAILED:{name}")
    return out


def prepare_transport(target: Target, profile: dict[str, str], *, start: bool = True) -> dict[str, object]:
    """Best-effort transport prep: CA push + tunnel spec/start. Never raises."""
    result: dict[str, object] = {"state": "READY"}
    try:
        spec = build_tunnel_spec(target, profile)
        result["ca"] = push_probe_ca(target)
        if start:
            spec_file = write_tunnel_spec(spec)
            try:
                output = start_tunnel(spec.name, spec_file)
                result["tunnel"] = {"name": spec.name, "state": "STARTED", "output": output[:240]}
            except Exception as exc:  # noqa: BLE001 - transport prep must not block registration
                result["tunnel"] = {"name": spec.name, "state": "FAILED", "code": "TUNNEL_START_FAILED", "detail": str(exc)[:160]}
        else:
            result["tunnel"] = {"name": spec.name, "state": "SKIPPED"}
    except Exception as exc:  # noqa: BLE001
        result["state"] = "FAILED"
        result["code"] = str(exc)[:120]
    return result
