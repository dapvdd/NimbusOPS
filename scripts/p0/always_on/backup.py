"""Encrypted SQLite backup, DPAPI key wrapping, isolated restore, and retention.

Design (§7.3 / §18):
- Online SQLite snapshot via sqlite3.Connection.backup() only (read-only source).
- Payload archived as tar.gz and encrypted with AESGCM using a random 256-bit
  data key.
- Data key is wrapped via native Windows DPAPI (crypt32.dll CryptProtectData /
  CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN) with entropy derived from the
  32-byte recovery key via salted PBKDF2-HMAC-SHA256.
- Recovery key lives only at <root_dir>/recovery/backup-recovery.key (0600 ACL)
  and is never embedded in archives, state, logs, or Git.
- Restore decrypts into an isolated directory, checks integrity and table row
  counts, and never modifies or overwrites live data.
"""
from __future__ import annotations

import contextlib
import ctypes
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import struct
import subprocess
import sys
import tarfile
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from scripts.p0.always_on.common import sha256_file, utc_now

CRYPTPROTECT_UI_FORBIDDEN = 0x1

_MAGIC = b"NOPS_BK1"
_SALT_LEN = 16
_NONCE_LEN = 12
_TAG_LEN = 32
_KDF_ITERATIONS = 100_000
_CREATE_NO_WINDOW = 0x08000000
_ARCHIVE_RE = re.compile(r"^nimbusops-(\d{8}T\d{6}Z)-([0-9a-f]{16})\.nimbusops\.enc$")


# ---------------------------------------------------------------------------
# Recovery key management
# ---------------------------------------------------------------------------


def backup_recovery_key_path(root_dir: Path) -> Path:
    """Return the path to the 32-byte backup recovery key (no side effects)."""
    return Path(root_dir) / "recovery" / "backup-recovery.key"


def _restrict_permissions(path: Path) -> None:
    """Restrict *path* to operator-only access (0600 on POSIX, single-user ACL on Windows).

    Fails closed by raising PermissionError on any missing identity or ACL/chmod failure.
    """
    if sys.platform == "win32":
        user = os.environ.get("USERNAME")
        if not user:
            raise PermissionError("USERNAME is unset; cannot enforce recovery key ACL")
        try:
            proc = subprocess.run(
                ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
                shell=False,
                creationflags=_CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise PermissionError(f"failed to enforce recovery key ACL on {path}: {exc}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise PermissionError(
                f"icacls failed (rc={proc.returncode}) on {path}: {detail}"
            )
        return
    try:
        os.chmod(path, 0o600)
    except OSError as exc:
        raise PermissionError(f"failed to enforce 0600 mode on {path}: {exc}") from exc


def _load_or_create_recovery_key(root_dir: Path) -> bytes:
    """Load the 32-byte recovery key, creating it once with operator-only ACL if absent."""
    key_path = backup_recovery_key_path(root_dir)
    if key_path.exists():
        raw = key_path.read_bytes()
        if len(raw) != 32:
            raise ValueError("recovery key is invalid")
        return raw

    key_path.parent.mkdir(parents=True, exist_ok=True)
    key = os.urandom(32)
    fd, tmp_name = tempfile.mkstemp(dir=key_path.parent, suffix=".key.tmp")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        # Enforce owner-only ACL/mode before any secret bytes are written to disk.
        _restrict_permissions(tmp_path)
        with open(tmp_path, "wb") as fh:
            fh.write(key)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, key_path)
        _restrict_permissions(key_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return key


def _derive_keys(ikm: bytes, salt: bytes) -> tuple[bytes, bytes]:
    """Derive 32-byte DPAPI entropy and 32-byte verification key via PBKDF2-HMAC-SHA256."""
    derived = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=64,
        salt=salt,
        iterations=_KDF_ITERATIONS,
    ).derive(ikm)
    return derived[:32], derived[32:]


# ---------------------------------------------------------------------------
# Native Windows DPAPI wrapper (module-level names for unit-test stubbing)
# ---------------------------------------------------------------------------


def _dpapi_call(protect: bool, data: bytes, entropy: bytes) -> bytes:
    if sys.platform != "win32":
        raise RuntimeError("DPAPI is only supported on Windows")

    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
        ]

    def _to_blob(raw: bytes) -> tuple[_DataBlob, Any]:
        if not raw:
            return _DataBlob(0, None), None
        buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        return _DataBlob(len(raw), buf), buf

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    fn.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    fn.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    in_blob, _in_buf = _to_blob(data)
    ent_blob, _ent_buf = _to_blob(entropy)
    out_blob = _DataBlob()

    ent_ptr = ctypes.byref(ent_blob) if entropy else None
    ok = fn(
        ctypes.byref(in_blob),
        None,
        ent_ptr,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )

    if not ok:
        raise ctypes.WinError()

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def dpapi_wrap(data: bytes, entropy: bytes) -> bytes:
    """Wrap *data* with Windows DPAPI (CRYPTPROTECT_UI_FORBIDDEN) and *entropy*."""
    return _dpapi_call(True, data, entropy)


def dpapi_unwrap(wrapped: bytes, entropy: bytes) -> bytes:
    """Unwrap *wrapped* with Windows DPAPI (CRYPTPROTECT_UI_FORBIDDEN) and *entropy*."""
    return _dpapi_call(False, wrapped, entropy)


# ---------------------------------------------------------------------------
# SQLite online snapshot & verification helpers
# ---------------------------------------------------------------------------


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _inspect_sqlite(db_path: Path) -> tuple[str, dict[str, int]]:
    """Run PRAGMA integrity_check and return (integrity, table_counts) read-only."""
    with contextlib.closing(
        sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    ) as conn:
        integrity_rows = conn.execute("PRAGMA integrity_check").fetchall()
        integrity = integrity_rows[0][0] if len(integrity_rows) == 1 else str(integrity_rows)
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        counts: dict[str, int] = {}
        for table in tables:
            counts[table] = int(
                conn.execute(f"SELECT COUNT(*) FROM {_quote_ident(table)}").fetchone()[0]
            )
        return integrity, counts


def _snapshot_sqlite(db_path: Path, snap_path: Path) -> dict[str, int]:
    """Snapshot *db_path* into *snap_path* via sqlite3.backup() without opening source for write."""
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"Database file not found: {db_path}")

    with contextlib.closing(
        sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    ) as src:
        with contextlib.closing(sqlite3.connect(str(snap_path))) as dst:
            src.backup(dst)

    integrity, counts = _inspect_sqlite(snap_path)
    if integrity != "ok":
        raise ValueError(f"Snapshot integrity check failed: {integrity}")
    return counts


# ---------------------------------------------------------------------------
# Archive create / restore / prune
# ---------------------------------------------------------------------------


def _utc(dt: datetime | None) -> datetime:
    if dt is None:
        return utc_now()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _atomic_write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def create_archive(
    db_path: Path,
    dest: Path,
    root_dir: Path,
    now: datetime | None = None,
    entropy: bytes | None = None,
) -> Path:
    """Create an encrypted backup archive of *db_path* inside *dest*."""
    ts = _utc(now)
    db_path = Path(db_path)
    dest = Path(dest)
    ikm = entropy if entropy is not None else _load_or_create_recovery_key(root_dir)

    with tempfile.TemporaryDirectory() as tmp_dir:
        snap_path = Path(tmp_dir) / db_path.name
        table_counts = _snapshot_sqlite(db_path, snap_path)
        db_bytes = snap_path.read_bytes()
        db_sha = sha256_file(snap_path)

    manifest = {
        "version": 1,
        "created_at": ts.isoformat(),
        "db_name": db_path.name,
        "db_sha256": db_sha,
        "table_counts": table_counts,
    }
    manifest_bytes = json.dumps(manifest, sort_keys=True, ensure_ascii=True).encode("utf-8")

    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w:gz") as tf:
        for arcname, content in (
            ("manifest.json", manifest_bytes),
            (f"db/{db_path.name}", db_bytes),
        ):
            info = tarfile.TarInfo(name=arcname)
            info.size = len(content)
            info.mode = 0o600
            info.mtime = int(ts.timestamp())
            tf.addfile(info, io.BytesIO(content))
    plaintext = tar_buf.getvalue()

    salt = os.urandom(_SALT_LEN)
    nonce = os.urandom(_NONCE_LEN)
    dpapi_entropy, auth_key = _derive_keys(ikm, salt)
    data_key = AESGCM.generate_key(bit_length=256)
    wrapped_key = dpapi_wrap(data_key, dpapi_entropy)

    aad_prefix = _MAGIC + salt + nonce + struct.pack(">I", len(wrapped_key)) + wrapped_key
    tag = hmac.new(auth_key, aad_prefix, hashlib.sha256).digest()
    ciphertext = AESGCM(data_key).encrypt(nonce, plaintext, aad_prefix + tag)
    envelope = aad_prefix + tag + ciphertext

    archive_name = f"nimbusops-{ts.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(8)}.nimbusops.enc"
    archive_path = dest / archive_name
    _atomic_write_bytes(archive_path, envelope)
    return archive_path


def restore_archive(
    archive: Path,
    dest: Path,
    root_dir: Path,
    entropy: bytes | None = None,
) -> dict[str, Any]:
    """Decrypt *archive* into isolated *dest*, verify integrity & counts, never touch live data."""
    if entropy is None:
        key_path = backup_recovery_key_path(root_dir)
        if not key_path.exists():
            raise ValueError(f"recovery key not found: {key_path}")
        ikm = key_path.read_bytes()
        if len(ikm) != 32:
            raise ValueError("recovery key is invalid")
    else:
        ikm = entropy

    raw = Path(archive).read_bytes()
    header_min = len(_MAGIC) + _SALT_LEN + _NONCE_LEN + 4 + _TAG_LEN
    if len(raw) < header_min or raw[: len(_MAGIC)] != _MAGIC:
        raise ValueError("invalid backup archive header")

    pos = len(_MAGIC)
    salt = raw[pos : pos + _SALT_LEN]
    pos += _SALT_LEN
    nonce = raw[pos : pos + _NONCE_LEN]
    pos += _NONCE_LEN
    (wrapped_len,) = struct.unpack(">I", raw[pos : pos + 4])
    pos += 4
    if pos + wrapped_len + _TAG_LEN > len(raw):
        raise ValueError("invalid backup archive key length")
    wrapped_key = raw[pos : pos + wrapped_len]
    pos += wrapped_len
    aad_prefix = raw[:pos]
    tag = raw[pos : pos + _TAG_LEN]
    pos += _TAG_LEN
    ciphertext = raw[pos:]

    dpapi_entropy, auth_key = _derive_keys(ikm, salt)
    expected_tag = hmac.new(auth_key, aad_prefix, hashlib.sha256).digest()
    if not hmac.compare_digest(expected_tag, tag):
        raise ValueError("recovery key mismatch")

    try:
        data_key = dpapi_unwrap(wrapped_key, dpapi_entropy)
    except Exception as exc:
        raise ValueError("recovery key unwrap failed") from exc

    try:
        plaintext = AESGCM(data_key).decrypt(nonce, ciphertext, aad_prefix + tag)
    except InvalidTag as exc:
        raise ValueError("backup archive decryption failed") from exc

    members: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(plaintext), mode="r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            if member.name.startswith("/") or ".." in Path(member.name).parts:
                raise ValueError(f"unsafe archive member path: {member.name}")
            extracted = tf.extractfile(member)
            if extracted is None:
                continue
            members[member.name] = extracted.read()

    if "manifest.json" not in members:
        raise ValueError("backup archive missing manifest.json")
    manifest = json.loads(members["manifest.json"].decode("utf-8"))
    db_name = manifest.get("db_name")
    if not isinstance(db_name, str) or not db_name or Path(db_name).name != db_name:
        raise ValueError("backup manifest contains invalid db_name")

    db_member = f"db/{db_name}"
    if db_member not in members:
        raise ValueError(f"backup archive missing database payload: {db_member}")

    dest = Path(dest)
    target_db = dest / db_name
    if target_db.exists():
        raise FileExistsError(f"isolated restore target already exists: {target_db}")

    db_bytes = members[db_member]
    if hashlib.sha256(db_bytes).hexdigest() != manifest.get("db_sha256"):
        raise ValueError("restored database checksum mismatch")

    with tempfile.TemporaryDirectory() as tmp_dir:
        staged_db = Path(tmp_dir) / db_name
        staged_db.write_bytes(db_bytes)
        integrity, restored_counts = _inspect_sqlite(staged_db)

    if integrity != "ok":
        raise ValueError(f"restored database integrity check failed: {integrity}")
    if restored_counts != manifest.get("table_counts"):
        raise ValueError(
            f"restored table count mismatch: expected {manifest.get('table_counts')}, "
            f"got {restored_counts}"
        )

    _atomic_write_bytes(target_db, db_bytes)

    return {
        "integrity": integrity,
        "host_count": restored_counts.get("hosts", 0),
        "table_counts": restored_counts,
        "counts_match": True,
        "restored_db": str(target_db),
        "created_at": manifest.get("created_at"),
    }


def prune(
    dest: Path,
    now: datetime | None = None,
    daily: int = 7,
    weekly: int = 4,
) -> list[Path]:
    """Retain *daily* daily + *weekly* weekly module-owned archives <= *now*; return removed."""
    cutoff_now = _utc(now)
    dest = Path(dest)
    if not dest.is_dir():
        return []

    parsed: list[tuple[datetime, Path]] = []
    for entry in dest.iterdir():
        if not entry.is_file():
            continue
        match = _ARCHIVE_RE.match(entry.name)
        if not match:
            continue
        ts = datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        parsed.append((ts, entry))

    parsed.sort(key=lambda item: (item[0], item[1].name), reverse=True)

    keep: set[Path] = set()
    # Archives timestamped after *cutoff_now* do not consume retention slots.
    eligible: list[tuple[datetime, Path]] = []
    for ts, path in parsed:
        if ts > cutoff_now:
            keep.add(path)
        else:
            eligible.append((ts, path))

    kept_daily_dates: set[date] = set()
    older: list[tuple[datetime, Path]] = []

    for ts, path in eligible:
        day = ts.date()
        if day not in kept_daily_dates and len(kept_daily_dates) < daily:
            kept_daily_dates.add(day)
            keep.add(path)
        elif day not in kept_daily_dates:
            older.append((ts, path))

    kept_weeks: set[tuple[int, int]] = set()
    kept_older_dates: set[date] = set()
    weekly_kept = 0

    for ts, path in older:
        if weekly_kept >= weekly:
            break
        iso = ts.isocalendar()
        week_key = (iso.year, iso.week)
        if week_key not in kept_weeks:
            kept_weeks.add(week_key)
            kept_older_dates.add(ts.date())
            keep.add(path)
            weekly_kept += 1

    if weekly_kept < weekly:
        for ts, path in older:
            if weekly_kept >= weekly:
                break
            if path not in keep and ts.date() not in kept_older_dates:
                kept_older_dates.add(ts.date())
                keep.add(path)
                weekly_kept += 1

    removed: list[Path] = []
    for _, path in parsed:
        if path not in keep:
            path.unlink()
            removed.append(path)

    return sorted(removed)
