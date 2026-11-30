"""Persist administrator target authorization using operator-owned SSH profiles."""

import base64
import binascii
import hashlib
import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any
from uuid import uuid4

from .ssh import Target, load_targets

# Demo targets that must survive a mistaken "remove selected target" click.
# ponytail: address-only guard; pin (address, machine_id) if a demo address is ever reused.
BASELINE_TARGET_ADDRESSES = frozenset({"192.168.56.107", "100.67.90.104"})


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
        or any(not isinstance(value.get(key), str) or not value[key]
               for key in ("identity_file", "known_hosts"))
        or ("ca_bundle" in value and not isinstance(value["ca_bundle"], str))
        for value in data.values()
    ):
        raise ValueError("SSH_PROFILES_INVALID")
    return data


def host_key_fingerprint(known_hosts: str, address: str, port: int) -> dict[str, Any] | None:
    """Return only public fingerprints of exactly pinned host keys.

    All matching entries are returned because SSH may present any pinned key
    type; showing one of several would let an operator verify the wrong key.
    Hashed, wildcard and @cert-authority entries are intentionally not
    resolved. Key material and file paths are never returned.
    """
    try:
        lines = Path(known_hosts).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return None
    needles = {address, f"[{address}]:{port}"}
    fingerprints: list[dict[str, str]] = []
    seen: set[str] = set()
    for line in lines:
        fields = line.split()
        if len(fields) < 3 or fields[0] not in needles:
            continue
        key_type, encoded = fields[1], fields[2]
        try:
            blob = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            continue
        digest = base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii").rstrip("=")
        item = {"key_type": key_type, "fingerprint": f"SHA256:{digest}"}
        marker = f"{key_type}:{digest}"
        if marker not in seen:
            seen.add(marker)
            fingerprints.append(item)
    if not fingerprints:
        return None
    return {"address": address, "port": port, "fingerprints": fingerprints}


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


def _write_targets(path: Path, targets: dict[str, Target]) -> None:
    data = {key: {k: v for k, v in asdict(item).items() if k != "id"}
            for key, item in targets.items()}
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".targets-", delete=False) as stream:
            temporary = stream.name
            json.dump(data, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary:
            Path(temporary).unlink(missing_ok=True)


def register_target(profile_id: str, **metadata: Any) -> Target:
    """Add authorization atomically; exclusive lock prevents lost updates."""
    profile = profiles().get(profile_id)
    if profile is None:
        raise ValueError("SSH_PROFILE_NOT_CONFIGURED")
    configured = os.environ.get("NIMBUSOPS_SSH_TARGETS_FILE")
    if not configured:
        raise ValueError("TARGET_REGISTRATION_NOT_CONFIGURED")
    # Profile supplies credential references only; an explicit target CA path
    # supplied by the ADMIN overrides the profile default without duplicating
    # keyword arguments.
    merged = dict(profile)
    merged.update(metadata)
    target = Target(id=str(uuid4()), **merged)
    path = Path(configured)
    lock = path.with_name(path.name + ".registration.lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("TARGET_REGISTRATION_BUSY") from None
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
        _write_targets(path, existing)
        return target
    finally:
        lock.unlink(missing_ok=True)


def unregister_target(target_id: str) -> Target:
    """Remove one authorization atomically; baseline demo targets are protected."""
    configured = os.environ.get("NIMBUSOPS_SSH_TARGETS_FILE")
    if not configured:
        raise ValueError("TARGET_REGISTRATION_NOT_CONFIGURED")
    path = Path(configured)
    lock = path.with_name(path.name + ".registration.lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("TARGET_REGISTRATION_BUSY") from None
    try:
        os.close(descriptor)
        existing = load_targets(path)
        target = existing.get(target_id)
        if target is None:
            raise ValueError("TARGET_NOT_AUTHORIZED")
        if target.address in BASELINE_TARGET_ADDRESSES:
            raise ValueError("BASELINE_TARGET_PROTECTED")
        del existing[target_id]
        _write_targets(path, existing)
        return target
    finally:
        lock.unlink(missing_ok=True)
