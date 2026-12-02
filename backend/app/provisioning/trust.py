"""Push only the public probe CA to the target's SSH account.

The controller's public certificate is not a secret. Keeping it in the login
user's home avoids changing system trust and needs no sudo; the reverse-tunnel
health probe uses it with ``curl --cacert``.

The pushed bundle must be a currently usable CA: an expired (or imminently
expiring) CA is rejected before anything is copied, so a stale probe CA fails
loudly at registration instead of breaking the tunnel health probe later.
"""

import os
import re
import shlex
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509

from .ssh import NO_WINDOW, Target, ssh_argv

REMOTE_PROBE_CA = ".nimbusops-ca.pem"

# A probe CA with less than this much life left is not worth pushing: the
# tunnel it validates would break before the operator notices.
_MIN_REMAINING = timedelta(days=30)

_CERT_BLOCK_RE = re.compile(
    r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.DOTALL
)


def probe_ca_source() -> Path | None:
    value = os.environ.get("NIMBUSOPS_PROBE_CA_FILE", "").strip()
    return Path(value) if value else None


def read_public_ca(path: Path, *, now: datetime | None = None) -> bytes:
    """Accept one ASCII PEM bundle of currently usable CA certificates.

    Rejects private key material, non-CA certificates, and any certificate
    that is not yet valid, expired, or expiring within ``_MIN_REMAINING``.
    """
    if not path.is_absolute() or not path.is_file():
        raise ValueError("PROBE_CA_FILE_INVALID")
    data = path.read_bytes()
    if b"PRIVATE KEY" in data:
        raise ValueError("PROBE_CA_MUST_BE_PUBLIC")
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("PROBE_CA_INVALID_PEM") from None
    blocks = _CERT_BLOCK_RE.findall(text)
    if not blocks:
        raise ValueError("PROBE_CA_INVALID_PEM")
    moment = now or datetime.now(timezone.utc)
    for block in blocks:
        try:
            cert = x509.load_pem_x509_certificate(block.encode("ascii"))
        except ValueError:
            raise ValueError("PROBE_CA_INVALID_PEM") from None
        try:
            basic = cert.extensions.get_extension_for_class(x509.BasicConstraints)
        except x509.ExtensionNotFound:
            raise ValueError("PROBE_CA_NOT_A_CA") from None
        if not basic.value.ca:
            raise ValueError("PROBE_CA_NOT_A_CA")
        if moment < cert.not_valid_before_utc:
            raise ValueError("PROBE_CA_NOT_YET_VALID")
        if moment >= cert.not_valid_after_utc:
            raise ValueError("PROBE_CA_EXPIRED")
        if cert.not_valid_after_utc - moment < _MIN_REMAINING:
            raise ValueError("PROBE_CA_EXPIRING_SOON")
    return data


def scp_argv(target: Target) -> list[str]:
    """Strict, pre-provisioned trust; no password, agent or extra forwarding."""
    return [
        "scp",
        "-q",
        "-F",
        "none",
        "-P",
        str(target.port),
        "-i",
        target.identity_file,
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "IdentityAgent=none",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        f"UserKnownHostsFile={target.known_hosts}",
        "-o",
        "GlobalKnownHostsFile=/dev/null",
        "-o",
        "PasswordAuthentication=no",
        "-o",
        "KbdInteractiveAuthentication=no",
        "-o",
        "ForwardAgent=no",
    ]


def _run(argv: list[str], *, timeout: int):
    return subprocess.run(
        argv,
        capture_output=True,
        timeout=timeout,
        check=False,
        creationflags=NO_WINDOW,
    )


def push_probe_ca(target: Target, *, source: Path | None = None, run=None, timeout: int = 20) -> dict[str, str]:
    """Copy and hash-verify the public probe CA as the authorized SSH user."""
    source = source or probe_ca_source()
    if source is None:
        return {"state": "SKIPPED", "code": "PROBE_CA_NOT_CONFIGURED"}
    try:
        data = read_public_ca(source)
    except ValueError as exc:
        return {"state": "FAILED", "code": str(exc)}
    runner = run or _run
    destination = f"{target.username}@{target.address}:{REMOTE_PROBE_CA}"
    try:
        copied = runner(scp_argv(target) + [str(source), destination], timeout=timeout)
        if copied.returncode:
            return {"state": "FAILED", "code": "PROBE_CA_PUSH_FAILED"}
        # chmod is deliberately non-fatal only for the mode; the hash is the proof.
        verify = runner(
            ssh_argv(target)
            + [shlex.join(["bash", "-c", f"chmod 600 {REMOTE_PROBE_CA}; sha256sum {REMOTE_PROBE_CA}"])],
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"state": "FAILED", "code": "PROBE_CA_TRANSPORT_FAILED"}
    digest = (verify.stdout or b"").decode("ascii", errors="ignore").split()[0] if (verify.stdout or b"").strip() else ""
    if verify.returncode or digest != __import__("hashlib").sha256(data).hexdigest():
        return {"state": "FAILED", "code": "PROBE_CA_HASH_MISMATCH"}
    return {"state": "PUSHED", "code": "PROBE_CA_READY", "remote_path": f"~/{REMOTE_PROBE_CA}"}
