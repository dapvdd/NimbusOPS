"""Persist administrator target authorization using operator-owned SSH profiles."""

import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any
from uuid import uuid4

from .ssh import Target, load_targets


def profiles() -> dict[str, dict[str, Any]]:
    """Read credential references; callers must not return these to browsers."""
    source = os.environ.get("NIMBUSOPS_SSH_PROFILES_FILE")
    if not source:
        return {}
    data = json.loads(Path(source).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or any(
        not isinstance(value, dict)
        or set(value) - {"identity_file", "known_hosts", "ca_bundle"}
        or not {"identity_file", "known_hosts"} <= set(value)
        for value in data.values()
    ):
        raise ValueError("SSH_PROFILES_INVALID")
    return data


def app_access_url_for(hostname: str) -> str | None:
    """Resolve an operator-configured browser URL by exact hostname; fail closed."""
    configured = os.environ.get("NIMBUSOPS_SSH_TARGETS_FILE")
    if not configured:
        return None
    try:
        targets = load_targets(Path(configured))
    except (ValueError, OSError):
        return None
    for target in targets.values():
        if target.hostname == hostname and target.app_access_url:
            return target.app_access_url
    return None


def register_target(profile_id: str, **metadata: Any) -> Target:
    """Add authorization atomically; exclusive lock prevents lost updates."""
    profile = profiles().get(profile_id)
    if profile is None:
        raise ValueError("SSH_PROFILE_NOT_CONFIGURED")
    configured = os.environ.get("NIMBUSOPS_SSH_TARGETS_FILE")
    if not configured:
        raise ValueError("TARGET_REGISTRATION_NOT_CONFIGURED")
    target = Target(id=str(uuid4()), **metadata, **profile)
    path = Path(configured)
    lock = path.with_name(path.name + ".registration.lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("TARGET_REGISTRATION_BUSY") from None
    temporary: str | None = None
    try:
        os.close(descriptor)
        existing = load_targets(path)
        if any(
            getattr(item, attr) == getattr(target, attr)
            for item in existing.values()
            for attr in ("machine_id", "hostname", "address")
        ):
            raise ValueError("TARGET_ALREADY_REGISTERED")
        existing[target.id] = target
        data = {key: {k: v for k, v in asdict(item).items() if k != "id"}
                for key, item in existing.items()}
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".targets-", delete=False) as stream:
            temporary = stream.name
            json.dump(data, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
        return target
    finally:
        if temporary:
            Path(temporary).unlink(missing_ok=True)
        lock.unlink(missing_ok=True)
