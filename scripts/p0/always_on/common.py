"""Shared helpers for the always-on operator harness.

Consumers: supervisor, cert_lifecycle, rehearsal, backup, status CLI.
No secrets, no network, no runtime side-effects at import time.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

# Root of the ProgramData state tree (operator-owned, outside repo).
ROOT: Path = Path(r"C:\ProgramData\NimbusOps\always-on")

# Repo root — two levels up from scripts/p0/always_on/.
REPO: Path = Path(__file__).parent.parent.parent.parent.resolve()


def state_path(name: str) -> Path:
    """Return the state file path for a named component."""
    return ROOT / "state" / name


def log_path(name: str) -> Path:
    """Return the log file path for a named component."""
    return ROOT / "logs" / name


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------

def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write *payload* to *path* atomically via a same-directory temp file.

    Uses os.replace so a crash during write leaves the original intact.
    ensure_ascii=True keeps the JSONL log safe for byte-level parsing.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=True))
        os.replace(tmp, path)  # monkeypatched in tests
    except Exception:
        # Clean up the temp file on any failure, including a patched os.replace.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def append_event(path: Path, event: dict[str, Any]) -> None:
    """Append *event* as a single JSONL line to *path* under an exclusive lock.

    Newline characters in string values are escaped so each line is valid JSON.
    Uses ensure_ascii=True to prevent multi-byte characters from embedding
    literal newlines across encodings.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # Strip literal newlines from every string value at the top level.
    cleaned = {
        k: v.replace("\n", "\\n").replace("\r", "\\r") if isinstance(v, str) else v
        for k, v in event.items()
    }
    line = json.dumps(cleaned, ensure_ascii=True) + "\n"
    with open(path, "a", encoding="utf-8") as fh:
        # Exclusive lock: msvcrt on Windows, fcntl on POSIX.
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, len(line.encode()))
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write(line)


# ---------------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------------

def utc_now() -> datetime:
    """Return the current UTC time as a timezone-aware datetime."""
    return datetime.now(tz=timezone.utc)


# ---------------------------------------------------------------------------
# Subprocess
# ---------------------------------------------------------------------------

_CREATE_NO_WINDOW = 0x08000000  # Windows only; ignored on other platforms


def run(argv: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    """Run *argv* and return the completed process (stdout/stderr captured).

    Uses CREATE_NO_WINDOW on Windows so child console windows do not flash.
    Raises subprocess.TimeoutExpired or subprocess.CalledProcessError on
    failure — callers decide whether to check returncode.
    """
    kwargs: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "timeout": timeout,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    return subprocess.run(argv, **kwargs)  # noqa: S603


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    """Return the lowercase hex SHA-256 digest of *path*."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def load_config(path: Path) -> dict[str, Any]:
    """Load and return a JSON config file as a dict."""
    return json.loads(path.read_text(encoding="utf-8"))
