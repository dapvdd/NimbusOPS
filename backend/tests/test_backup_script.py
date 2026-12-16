"""Backup/restore tool: online backup, retention, WAL-safe restore."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import backup_sqlite  # noqa: E402


def _make_db(path: Path, value: str) -> None:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t (v TEXT)")
    conn.execute("INSERT INTO t VALUES (?)", (value,))
    conn.commit()
    conn.close()


def _read(path: Path) -> str:
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT v FROM t").fetchone()[0]
    finally:
        conn.close()


def test_backup_and_restore_round_trip(tmp_path):
    db = tmp_path / "nimbusops.db"
    _make_db(db, "before")
    snap = backup_sqlite.backup(db, tmp_path / "backups", keep=14)
    assert backup_sqlite.integrity_ok(snap)
    _make_db(tmp_path / "other.db", "x")  # unrelated file untouched
    conn = sqlite3.connect(db)
    conn.execute("UPDATE t SET v='after'")
    conn.commit()
    conn.close()
    # Stale sidecars must not survive a restore.
    Path(str(db) + "-wal").write_bytes(b"stale")
    Path(str(db) + "-shm").write_bytes(b"stale")
    backup_sqlite.restore(snap, db)
    assert _read(db) == "before"
    assert backup_sqlite.integrity_ok(db)


def test_backup_retention_prunes_oldest(tmp_path):
    db = tmp_path / "nimbusops.db"
    _make_db(db, "v")
    out = tmp_path / "backups"
    out.mkdir()
    for name in ("nimbusops-20260101T000000Z.db", "nimbusops-20260102T000000Z.db"):
        _make_db(out / name, "old")
    backup_sqlite.backup(db, out, keep=2)
    remaining = sorted(p.name for p in out.glob("nimbusops-*.db"))
    assert len(remaining) == 2
    assert "nimbusops-20260101T000000Z.db" not in remaining
