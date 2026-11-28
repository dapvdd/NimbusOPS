"""Tests for scripts/p0/always_on/backup.py — Task 8 (TDD)."""
from __future__ import annotations

import hashlib
import hmac
import inspect
import io
import json
import sqlite3
import struct
import subprocess
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from scripts.p0.always_on import backup
from scripts.p0.always_on.backup import (
    backup_recovery_key_path,
    create_archive,
    prune,
    restore_archive,
)
from scripts.p0.always_on.common import sha256_file


@pytest.fixture
def backup_case(tmp_path, monkeypatch):
    # DPAPI is Windows-only; unit tests use a reversible local stub.
    monkeypatch.setattr(backup, "dpapi_wrap", lambda data, entropy: b"WRAP" + data)
    monkeypatch.setattr(backup, "dpapi_unwrap", lambda data, entropy: data[4:])
    db = tmp_path / "demo.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.execute("create table hosts (id text)")
        conn.execute("insert into hosts values ('demo-host')")
    root = tmp_path / "pki-root"
    wrong = tmp_path / "wrong-root"
    backups = tmp_path / "backups"
    fixed_now = datetime(2026, 11, 28, tzinfo=timezone.utc)
    archive = create_archive(db, backups, root, now=fixed_now)
    return SimpleNamespace(
        db=db,
        root=root,
        wrong=wrong,
        backups=backups,
        archive=archive,
        now=fixed_now,
        out=tmp_path / "restore",
    )


def test_roundtrip_and_integrity(backup_case):
    out = restore_archive(backup_case.archive, backup_case.out, backup_case.root)
    assert out["integrity"] == "ok" and out["host_count"] == 1


def test_wrong_recovery_key_fails(backup_case):
    with pytest.raises(ValueError, match="recovery key"):
        restore_archive(backup_case.archive, backup_case.out, backup_case.wrong)


def test_no_secret_in_archive_or_state(backup_case):
    data = backup_case.archive.read_bytes()
    assert b"PRIVATE KEY" not in data and b"NIMBUSOPS_TOKEN_PEPPER" not in data


def test_backup_does_not_modify_source(backup_case):
    before = sha256_file(backup_case.db)
    create_archive(backup_case.db, backup_case.backups, backup_case.root, now=backup_case.now)
    assert sha256_file(backup_case.db) == before


def test_prune_keeps_7_daily_4_weekly(backup_case):
    # R5: backup_case already created 1 archive at fixed_now and repeated calls
    # never overwrite, so 1 + 15 = 16 archives exist before prune().
    for day in range(15):
        create_archive(
            backup_case.db,
            backup_case.backups,
            backup_case.root,
            now=backup_case.now - timedelta(days=day),
        )
    removed = prune(backup_case.backups, now=backup_case.now)
    assert len(list(backup_case.backups.glob("*.nimbusops.enc"))) == 7 + 4
    assert len(removed) == 16 - (7 + 4)


# ---------------------------------------------------------------------------
# Focused R5 / security / isolation tests
# ---------------------------------------------------------------------------


def test_prune_15_archives_clean_dir(backup_case):
    clean_dir = backup_case.backups.parent / "prune-15"
    for day in range(15):
        create_archive(
            backup_case.db,
            clean_dir,
            backup_case.root,
            now=backup_case.now - timedelta(days=day),
        )
    removed = prune(clean_dir, now=backup_case.now)
    assert len(list(clean_dir.glob("*.nimbusops.enc"))) == 7 + 4
    assert len(removed) == 15 - (7 + 4)


def test_repeated_fixed_now_never_overwrites(backup_case):
    a1 = create_archive(backup_case.db, backup_case.backups, backup_case.root, now=backup_case.now)
    a2 = create_archive(backup_case.db, backup_case.backups, backup_case.root, now=backup_case.now)
    assert a1 != a2
    assert backup_case.archive.exists() and a1.exists() and a2.exists()
    assert a1.name.endswith(".nimbusops.enc") and a2.name.endswith(".nimbusops.enc")


def test_dpapi_module_level_stubs_called_with_derived_entropy(tmp_path, monkeypatch):
    calls: list[tuple[str, int, bytes]] = []

    def fake_wrap(data: bytes, entropy: bytes) -> bytes:
        calls.append(("wrap", len(data), entropy))
        return b"WRAP" + data

    def fake_unwrap(wrapped: bytes, entropy: bytes) -> bytes:
        calls.append(("unwrap", len(wrapped), entropy))
        assert wrapped.startswith(b"WRAP")
        return wrapped[4:]

    monkeypatch.setattr(backup, "dpapi_wrap", fake_wrap)
    monkeypatch.setattr(backup, "dpapi_unwrap", fake_unwrap)

    db = tmp_path / "demo.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.execute("create table hosts (id text)")
        conn.execute("insert into hosts values ('h1')")
    root = tmp_path / "pki-root"
    backups = tmp_path / "backups"
    archive = create_archive(db, backups, root, now=datetime(2026, 11, 28, tzinfo=timezone.utc))
    out = restore_archive(archive, tmp_path / "restore", root)
    assert out["integrity"] == "ok" and out["host_count"] == 1
    assert [c[0] for c in calls] == ["wrap", "unwrap"]
    assert len(calls[0][2]) == 32
    assert calls[0][2] == calls[1][2]


def test_mismatched_existing_recovery_key_fails(backup_case):
    wrong_key_path = backup_recovery_key_path(backup_case.wrong)
    wrong_key_path.parent.mkdir(parents=True, exist_ok=True)
    wrong_key_path.write_bytes(b"X" * 32)
    with pytest.raises(ValueError, match="recovery key"):
        restore_archive(backup_case.archive, backup_case.out, backup_case.wrong)


def test_recovery_key_path_only_returns_path_and_key_not_in_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "dpapi_wrap", lambda data, entropy: b"WRAP" + data)
    monkeypatch.setattr(backup, "dpapi_unwrap", lambda data, entropy: data[4:])
    root = tmp_path / "root-only"
    key_path = backup_recovery_key_path(root)
    assert key_path == root / "recovery" / "backup-recovery.key"
    assert not key_path.exists()

    db = tmp_path / "demo.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.execute("create table hosts (id text)")
    archive = create_archive(db, tmp_path / "backups", root)
    assert key_path.exists()
    raw_key = key_path.read_bytes()
    assert len(raw_key) == 32
    assert raw_key not in archive.read_bytes()


def test_prune_ignores_unrelated_files(backup_case):
    unrelated = backup_case.backups / "notes.txt"
    unrelated.write_text("keep me", encoding="utf-8")
    foreign = backup_case.backups / "foreign.nimbusops.enc"
    foreign.write_bytes(b"not-ours")
    removed = prune(backup_case.backups, now=backup_case.now)
    assert removed == []
    assert unrelated.exists() and foreign.exists()


def test_restore_does_not_overwrite_existing_dest_db(backup_case):
    restore_archive(backup_case.archive, backup_case.out, backup_case.root)
    with pytest.raises(FileExistsError):
        restore_archive(backup_case.archive, backup_case.out, backup_case.root)


def test_no_live_db_path_in_backup_module():
    source = inspect.getsource(backup)
    assert "nimbusops-ubuntu-p0-0xk_lcve" not in source


def test_tampered_archive_fails_closed(backup_case):
    raw = bytearray(backup_case.archive.read_bytes())
    raw[-5] ^= 0xFF
    tampered = backup_case.backups / "nimbusops-20261128T000000Z-ffffffffffffffff.nimbusops.enc"
    tampered.write_bytes(bytes(raw))
    with pytest.raises(ValueError):
        restore_archive(tampered, backup_case.out, backup_case.root)


def test_prune_multi_month_keeps_7_daily_and_4_distinct_weeks(backup_case):
    multi_dir = backup_case.backups.parent / "prune-multi"
    for day in range(45):
        create_archive(
            backup_case.db,
            multi_dir,
            backup_case.root,
            now=backup_case.now - timedelta(days=day),
        )
    removed = prune(multi_dir, now=backup_case.now)
    remaining = list(multi_dir.glob("*.nimbusops.enc"))
    assert len(remaining) == 7 + 4
    assert len(removed) == 45 - (7 + 4)

    retained_ts = sorted(
        (
            datetime.strptime(
                backup._ARCHIVE_RE.match(p.name).group(1), "%Y%m%dT%H%M%SZ"
            ).replace(tzinfo=timezone.utc)
            for p in remaining
        ),
        reverse=True,
    )
    daily_dates = {ts.date() for ts in retained_ts[:7]}
    assert len(daily_dates) == 7
    older_kept = [ts for ts in retained_ts if ts.date() not in daily_dates]
    assert len(older_kept) == 4
    assert len({(ts.isocalendar().year, ts.isocalendar().week) for ts in older_kept}) == 4


def test_recovery_key_acl_enforcement_fails_closed(tmp_path, monkeypatch):
    # Windows icacls invocation & failure path
    monkeypatch.setattr(backup.sys, "platform", "win32")
    monkeypatch.setenv("USERNAME", "operator")
    calls = []

    def ok_run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(backup.subprocess, "run", ok_run)
    root_ok = tmp_path / "acl-ok"
    key = backup._load_or_create_recovery_key(root_ok)
    assert len(key) == 32
    assert len(calls) == 2
    assert calls[0][0] == "icacls" and "/inheritance:r" in calls[0] and "operator:F" in calls[0]

    # icacls nonzero returncode -> PermissionError and no key file created
    monkeypatch.setattr(
        backup.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 5, "", "Access is denied"),
    )
    root_fail = tmp_path / "acl-fail"
    with pytest.raises(PermissionError, match="icacls failed"):
        backup._load_or_create_recovery_key(root_fail)
    assert not backup_recovery_key_path(root_fail).exists()

    # Unset USERNAME -> PermissionError
    monkeypatch.delenv("USERNAME", raising=False)
    root_nouser = tmp_path / "acl-nouser"
    with pytest.raises(PermissionError, match="USERNAME"):
        backup._load_or_create_recovery_key(root_nouser)
    assert not backup_recovery_key_path(root_nouser).exists()

    # POSIX chmod failure -> PermissionError
    monkeypatch.setattr(backup.sys, "platform", "linux")

    def fail_chmod(path, mode):
        raise OSError("chmod denied")

    monkeypatch.setattr(backup.os, "chmod", fail_chmod)
    root_posix = tmp_path / "acl-posix"
    with pytest.raises(PermissionError, match="0600"):
        backup._load_or_create_recovery_key(root_posix)
    assert not backup_recovery_key_path(root_posix).exists()


def test_restore_validation_failure_leaves_dest_clean_for_retry(backup_case):
    # Build a validly-encrypted archive whose manifest has a bad db_sha256.
    ikm = backup_recovery_key_path(backup_case.root).read_bytes()
    db_bytes = backup_case.db.read_bytes()
    manifest = {
        "version": 1,
        "created_at": backup_case.now.isoformat(),
        "db_name": backup_case.db.name,
        "db_sha256": "0" * 64,
        "table_counts": {"hosts": 1},
    }
    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w:gz") as tf:
        for arcname, content in (
            ("manifest.json", json.dumps(manifest).encode("utf-8")),
            (f"db/{backup_case.db.name}", db_bytes),
        ):
            info = tarfile.TarInfo(name=arcname)
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))

    salt = b"S" * 16
    nonce = b"N" * 12
    dpapi_entropy, auth_key = backup._derive_keys(ikm, salt)
    data_key = AESGCM.generate_key(bit_length=256)
    wrapped_key = backup.dpapi_wrap(data_key, dpapi_entropy)
    aad_prefix = backup._MAGIC + salt + nonce + struct.pack(">I", len(wrapped_key)) + wrapped_key
    tag = hmac.new(auth_key, aad_prefix, hashlib.sha256).digest()
    ct = AESGCM(data_key).encrypt(nonce, tar_buf.getvalue(), aad_prefix + tag)

    bad_archive = backup_case.backups / "nimbusops-20261128T000000Z-aaaaaaaaaaaaaaaa.nimbusops.enc"
    bad_archive.write_bytes(aad_prefix + tag + ct)

    with pytest.raises(ValueError, match="checksum mismatch"):
        restore_archive(bad_archive, backup_case.out, backup_case.root)
    assert not (backup_case.out / backup_case.db.name).exists()

    # Retry into the same dest with the valid archive must now succeed.
    out = restore_archive(backup_case.archive, backup_case.out, backup_case.root)
    assert out["integrity"] == "ok" and out["host_count"] == 1


def test_prune_future_archive_does_not_consume_daily_slot(backup_case):
    fut_dir = backup_case.backups.parent / "prune-future"
    create_archive(
        backup_case.db,
        fut_dir,
        backup_case.root,
        now=backup_case.now + timedelta(days=5),
    )
    for day in range(8):
        create_archive(
            backup_case.db,
            fut_dir,
            backup_case.root,
            now=backup_case.now - timedelta(days=day),
        )
    removed = prune(fut_dir, now=backup_case.now, daily=7, weekly=0)
    # The 1 future archive is untouched and does not displace any of the 7 daily slots.
    assert len(list(fut_dir.glob("*.nimbusops.enc"))) == 8
    assert len(removed) == 1


