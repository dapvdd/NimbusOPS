"""Tests for scripts/p0/always_on/backup.py — Task 8 (TDD)."""
from __future__ import annotations

import inspect
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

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

