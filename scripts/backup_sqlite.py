#!/usr/bin/env python3
"""Online SQLite backup / restore for the NimbusOps control plane.

Backup uses the SQLite online backup API (sqlite3.Connection.backup), so it
is consistent while the server is running with WAL active — never copy the
live .db file by hand. Backups are written to a temp file, integrity
checked, then atomically renamed; retention prunes older snapshots.

Restore replaces the target database with a verified snapshot. Stop the
control server first. Stale -wal/-shm sidecars of the target are removed
before the snapshot is put in place (they belong to the old database and
must never be replayed onto the restored one), and the restored file is
integrity checked before this tool reports success.

Usage:
  python scripts/backup_sqlite.py backup  --db backend/nimbusops.db \
      --out-dir backups --keep 14
  python scripts/backup_sqlite.py restore --snapshot backups/<file>.db \
      --db backend/nimbusops.db
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def integrity_ok(path: Path) -> bool:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        return bool(row) and row[0] == "ok"
    finally:
        conn.close()


def backup(db: Path, out_dir: Path, keep: int) -> Path:
    if not db.is_file():
        raise SystemExit(f"database not found: {db}")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    final = out_dir / f"nimbusops-{stamp}.db"
    if final.exists():
        raise SystemExit(f"backup already exists (refusing to overwrite): {final}")
    fd, tmp_name = tempfile.mkstemp(dir=out_dir, prefix=".backup-", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        if not integrity_ok(tmp):
            raise SystemExit("backup failed integrity_check; snapshot discarded")
        os.replace(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)
    if keep > 0:
        snapshots = sorted(out_dir.glob("nimbusops-*.db"))
        for old in snapshots[:-keep] if len(snapshots) > keep else []:
            old.unlink()
    return final


def restore(snapshot: Path, db: Path) -> None:
    if not snapshot.is_file():
        raise SystemExit(f"snapshot not found: {snapshot}")
    if not integrity_ok(snapshot):
        raise SystemExit("snapshot failed integrity_check; refusing to restore")
    db.parent.mkdir(parents=True, exist_ok=True)
    # Sidecars belong to the old database generation: remove them before
    # swapping the main file so WAL frames are never replayed onto the
    # restored snapshot. The server must be stopped while this runs.
    for suffix in ("-wal", "-shm"):
        Path(str(db) + suffix).unlink(missing_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=db.parent, prefix=".restore-", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out, snapshot.open("rb") as inp:
            while chunk := inp.read(1024 * 1024):
                out.write(chunk)
        os.replace(tmp, db)
    finally:
        tmp.unlink(missing_ok=True)
    if not integrity_ok(db):
        raise SystemExit("restored database failed integrity_check")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_backup = sub.add_parser("backup")
    p_backup.add_argument("--db", type=Path, required=True)
    p_backup.add_argument("--out-dir", type=Path, required=True)
    p_backup.add_argument("--keep", type=int, default=14,
                          help="snapshots to retain (0 = keep all)")
    p_restore = sub.add_parser("restore")
    p_restore.add_argument("--snapshot", type=Path, required=True)
    p_restore.add_argument("--db", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "backup":
        print(backup(args.db, args.out_dir, args.keep))
    else:
        restore(args.snapshot, args.db)
        print(f"restored {args.snapshot} -> {args.db} (integrity ok)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
