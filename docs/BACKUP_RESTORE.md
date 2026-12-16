# Backup, restore, and migration

Scope: the control server's SQLite database (hosts, credential hashes,
telemetry, operations, audit). Agent identity files are backed up per host.
Tool: `scripts/backup_sqlite.py` (tested in
`backend/tests/test_backup_script.py`).

## Backup (online, safe while serving)

Uses the SQLite online backup API — never copy the live `.db` file by hand
while WAL is active. The snapshot is written to a temp file, integrity
checked, atomically renamed, and older snapshots are pruned to `--keep`.

```bash
python scripts/backup_sqlite.py backup \
  --db backend/nimbusops.db --out-dir backups --keep 14
# Docker/compose: the DB lives in the nimbusops-data volume at /data;
# run the same tool against a mounted copy or `docker compose exec api`
# with the volume path, and copy snapshots out of the volume.
```

Also back up, **separately** from database snapshots:

- `.env` / `backend.env` (contains `NIMBUSOPS_TOKEN_PEPPER` — without the
  same pepper, restored token hashes will not verify).
- Each agent's identity file (`~/.nimbusops/agent.json`) if hosts must
  survive control-plane loss without re-enrollment (contains agent token).

## Restore (server stopped)

```bash
python scripts/backup_sqlite.py restore \
  --snapshot backups/nimbusops-<stamp>.db --db backend/nimbusops.db
```

The tool refuses a snapshot that fails `PRAGMA integrity_check`, removes
stale `-wal`/`-shm` sidecars of the target **before** swapping the main
file (they belong to the old database generation and must never replay onto
the restored one), replaces atomically, and re-checks integrity. On boot
the app runs additive, idempotent migrations, so older snapshots converge
to the current schema.

## Rollback of application upgrades

Schema changes are additive (new tables/columns with defaults;
`inventory_snapshots` is derived data). To roll back: stop, check out the
previous commit, start. Old code ignores new columns/tables; no downgrade
script is required. Restore from backup if data itself must roll back.

## Retention

- Backup snapshots: `--keep` (default 14).
- Telemetry: `NIMBUSOPS_TELEMETRY_RETENTION_ROWS` per host.
- Audit/sessions/operations: `NIMBUSOPS_*_RETENTION_DAYS` pruning; active
  rows are never pruned.

## Integrity checks

```sql
PRAGMA integrity_check;   -- expect "ok" after restore, before serving
PRAGMA journal_mode;      -- expect "wal"
```
