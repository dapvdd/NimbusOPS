# Alembic Migration Plan

Status: **proposal / plan only**. This document does not change any code,
schema, or dependency. It describes how NimbusOps could move from the current
hand-written, additive-only migrator to Alembic, so the owner can decide
whether and when to do that work.

This plan was written against `main` at `0a2e54c`. Names below (functions,
tables, columns, markers) are the ones that exist in that tree; re-verify them
before executing, because the manual migrator is still evolving.

## 1. Motivation

Today schema evolution is hand-written SQL in
`backend/app/core/migrations.py`, executed on every startup. That approach has
worked because every change so far has been additive (new tables, new columns
with constant defaults, backfill by `UPDATE`). Its limits are already visible:

- **No revision history.** There is no ordered, reviewable chain of schema
  versions. The only records are two marker tables
  (`phase3b_migration_marker` with revision `0002_phase3b`, and
  `sprint5_migration_marker` with revision `0003_sprint5`), and neither gates
  execution — both migrators re-inspect the schema and re-run idempotently on
  every boot.
- **No downgrade.** There is no way to roll a schema change back other than
  restoring a database backup. The Phase 3B review already recorded this as
  acceptable-for-now for additive schema, with Alembic as the follow-up.
- **Additive-only ceiling.** Renames, type changes, dropping columns, adding
  `NOT NULL` without a constant default, or changing constraints cannot be
  expressed safely by the current `ALTER TABLE ... ADD COLUMN` pattern,
  especially on SQLite (see §8). The first change of that kind forces either a
  table-rebuild hand-written in SQL or a migration tool.
- **Drift risk between models and DDL.** The SQLAlchemy models
  (`backend/app/models/__init__.py`, `backend/app/models/provisioning.py`) and
  the hand-written DDL (`_NEW_TABLES`, `_S5_TABLES`, `_NEW_HOST_COLUMNS`, …)
  describe the same schema twice. Nothing mechanically checks that they agree;
  `create_all()` on a fresh database builds tables from the models, while an
  upgraded legacy database gets its shape from the DDL strings, so the two
  paths can silently diverge (column types, defaults, index names,
  constraints).
- **Prior decision.** This is not a new idea: decision O7 in
  `docs/PHASE3B_ARCHITECTURE.md` accepted Alembic with additive-only revisions,
  `docs/PHASE3B_MIGRATION_PLAN.md` §3.1 recommended introducing it, and the
  implementation deferred it (`docs/PHASE3B_FINAL_ACCEPTANCE.md`,
  `docs/PHASE3B_VERIFICATION.md`: "Alembic wiring deferred … converting it to
  Alembic revisions is Phase 4 work"). `docs/NIMBUSOPS_V1_RELEASE_CANDIDATE.md`
  and `docs/PHASE6_RELEASE_READINESS.md` still list "No Alembic" as a known
  gap. This plan is the concrete version of that deferred work.

Alembic gives: a versioned revision chain with `upgrade`/`downgrade`,
autogenerate diffs against `Base.metadata` (which mechanically surfaces
model/DDL drift), a single `alembic_version` table recording where a database
is, and a standard path if the project later moves from SQLite to PostgreSQL.

## 2. Current state (as of `0a2e54c`)

### 2.1 Startup sequence

`backend/app/main.py` (`lifespan`) runs, in order, on every boot:

1. `create_all()` from `backend/app/core/db.py` —
   `Base.metadata.create_all(bind=engine)`. Creates any missing tables from
   the models; never alters existing tables.
2. `upgrade_phase3b()` from `backend/app/core/migrations.py`.
3. `run_sprint5_migrations()` from the same module (must run after Phase 3B,
   because it relies on columns Phase 3B added).
4. `seed_templates(db)` (data seeding, not schema).

There is no Alembic in the tree: no `backend/alembic/`, no `alembic.ini`, and
no `alembic` entry in `backend/requirements.txt` (which pins
`sqlalchemy==2.0.43`).

### 2.2 Engine and settings

- `backend/app/core/db.py` builds a module-level `engine` from
  `get_settings().database_url`, resolving relative `sqlite:///./` paths
  against `backend/` regardless of cwd (`_database_url()`), with
  `check_same_thread: False` for SQLite.
- A connect event (`_set_sqlite_pragma`) sets `PRAGMA foreign_keys=ON`,
  `PRAGMA busy_timeout=5000`, and `PRAGMA journal_mode=WAL` on SQLite.
- `backend/app/core/config.py`: `Settings` (pydantic-settings,
  `env_prefix="NIMBUSOPS_"`, `env_file=".env"`) provides `database_url`, i.e.
  it is set via `NIMBUSOPS_DATABASE_URL`. Any Alembic `env.py` must read the
  URL through this same path — including the relative-path resolution in
  `_database_url()` — or migrations could target a different file than the
  app.

### 2.3 Models

`Base` is a SQLAlchemy `DeclarativeBase` in `backend/app/models/__init__.py`.
Tables defined there: `hosts`, `telemetry`, `enrollment_audit`,
`deployment_templates`, `managed_deployments`, `deployment_operations`,
`operation_events`, `bootstrap_tokens`, `operators`, `operator_sessions`,
`host_events`, `inventory_snapshots`. `backend/app/models/provisioning.py`
adds the thirteen Sprint 5 tables: `provisioning_machines`,
`provisioning_connections`, `provisioning_targets`,
`provisioning_validations`, `provisioning_jobs`, `provisioning_requests`,
`provisioning_ownership`, `provisioning_attempts`, `provisioning_events`,
`provisioning_grants`, `provisioning_credential_commits`,
`provisioning_challenges`, `provisioning_receipts`.

Note: the marker tables (`phase3b_migration_marker`,
`sprint5_migration_marker`) are **not** models; they exist only in DDL.

### 2.4 What the manual migrator does

`upgrade_phase3b(database_url=None)`:

- Creates tables from `_NEW_TABLES` if missing: `bootstrap_tokens`,
  `operators`, `operator_sessions`, `host_events`, `inventory_snapshots`.
- Adds columns to `hosts` (`_NEW_HOST_COLUMNS`): `enrollment_status`
  (backfill `'ENROLLED'`), `docker_enabled` (`0`), `credential_version` (`1`),
  `previous_token_hash`, `previous_token_expires_at`, `environment`
  (`'PRIVATE'`), `agent_mode` (no backfill — `NULL` means "not reported").
- Adds `bootstrap_tokens.intent` (backfill `'enroll'`, `_NEW_TOKEN_COLUMNS`)
  and `deployment_operations.timeout_at` / `claim_generation` (backfill `0`,
  `_NEW_OP_COLUMNS`).
- Adds `_EXTRA_COLUMNS`: `operator_sessions.last_seen_at`, and
  `inventory_snapshots.incomplete` / `reported_count` / `truncated` /
  `managed_only` / `total_containers`.
- Creates indexes (`_INDEXES`, plus the critical unique indexes
  `ux_ops_inflight_deployment`, `ux_bootstrap_tokens_active_hostname`,
  `ix_inventory_snapshots_host` — see `CRITICAL_UNIQUE_INDEXES` and
  `critical_index_issues()`; absence due to legacy duplicates degrades
  readiness rather than failing startup).
- Records revision `0002_phase3b` in `phase3b_migration_marker` once.

`run_sprint5_migrations(database_url=None)`:

- Creates the thirteen `provisioning_*` tables from `_S5_TABLES` if missing,
  with their unique/check constraints (e.g.
  `provisioning_targets.canonical_key` unique, `expected_revocation_revision`
  `CHECK (... >= 0)` on `provisioning_validations`, `provisioning_grants`,
  `provisioning_credential_commits`) and indexes (`ix_jobs_dispatch`,
  `ix_jobs_target_created`, `ix_events_job_sequence`, `ix_attempts_job_status`,
  `ix_receipts_job_id`, `ix_grants_job_expires`, …).
- Adds `hosts.revocation_revision` (`INTEGER NOT NULL DEFAULT 0`, backfill
  `0`, `_S5_HOST_COLUMNS`).
- Records revision `0003_sprint5` in `sprint5_migration_marker` once.

`assert_provisioning_readiness()` additionally verifies, among other things,
required unique indexes (matched by indexed column set, not name), duplicate
`provisioning_targets.canonical_key` collisions (reported, never deleted),
`PRAGMA synchronous=FULL`, and marker presence. It is a readiness gate, not a
migrator, and should survive any Alembic transition unchanged.

Safety properties to preserve: additive-only, idempotent, check-before-alter,
existing rows keep their ids/credentials, rows are never deleted to make a
migration pass.

### 2.5 Existing tests

- `backend/tests/test_migration.py` — fresh DB creates Phase 3B structures,
  new-host defaults, legacy DB backfill and survival of existing rows
  (`test_legacy_db_backfill_and_davidlab_survival`), idempotent re-run
  (`test_upgrade_is_idempotent`).
- `backend/tests/provisioning/test_schema_migration.py` — Sprint 5 tables,
  columns, unique constraints, composite PK, `hosts.revocation_revision`
  default, byte-identical existing rows except new defaults, re-run no-op,
  marker recorded once, FK `RESTRICT` behaviour, required indexes, readiness
  fail-closed cases.

These tests define the behavioural contract the Alembic baseline must satisfy;
they should keep passing throughout the transition (§6).

## 3. Proposed Alembic architecture

Layout (mirroring the deferred Phase 3B plan, updated to current reality):

```
backend/
  alembic.ini
  alembic/
    env.py
    script.py.mako
    versions/
      0001_baseline.py
      ...future revisions...
```

- **Dependency:** add a pinned `alembic` to `backend/requirements.txt`
  (compatible with the pinned `sqlalchemy==2.0.43`) and regenerate
  `backend/constraints.txt` the same way CI does. Pin exactly, like the other
  direct dependencies.
- **`env.py` reads the same settings as the app.** It must obtain the URL via
  `backend.app.core.config.get_settings().database_url` and apply the same
  relative-SQLite-path resolution as `backend/app/core/db.py::_database_url()`
  (ideally by importing/reusing that helper rather than copying it — if it
  stays private, exposing a public wrapper in `db.py` is part of the
  execution PR, not this plan). `sqlalchemy.url` in `alembic.ini` should be a
  placeholder that `env.py` always overrides, so nobody migrates the wrong
  database by running Alembic with a stale ini value. Escape `%` in the URL
  for configparser (`url.replace("%", "%%")`) if it is ever written into the
  Alembic config.
- **`target_metadata`:** import `Base` from `backend.app.models` and also
  import `backend.app.models.provisioning` so all thirteen provisioning
  tables are registered on the metadata before autogenerate/compare runs.
  (Verify how `backend/app/models/__init__.py` re-exports provisioning models;
  if it already imports them, one import suffices — check, don't assume.)
  Marker tables are not in the metadata: autogenerate must be told to ignore
  `phase3b_migration_marker`, `sprint5_migration_marker`, and `alembic_version`
  itself (e.g. via `include_object` / `include_name` in `env.py`), or every
  autogenerate will propose dropping them.
- **SQLite batch mode:** configure `render_as_batch=True` in
  `context.configure(...)` (both online and offline paths) so future
  revisions that alter columns/constraints use Alembic's table-rebuild
  ("batch") operations instead of `ALTER TABLE` forms SQLite does not support.
  Also set `compare_type=True` and `compare_server_default=True` so
  autogenerate catches type/default drift between models and DDL-created
  databases — expect the first autogenerate diff to be non-empty for exactly
  this reason (see §4), and review it rather than blindly applying it.
- **Pragmas:** Alembic's engine/connection in `env.py` should apply the same
  SQLite pragmas as the app (`foreign_keys=ON`, `busy_timeout=5000`,
  `journal_mode=WAL`), and batch rebuilds must be tested with
  `foreign_keys=ON`, because table rebuilds interact with FK references
  (Alembic handles this by toggling `PRAGMA foreign_keys` around batch
  operations in some configurations — verify behaviour in tests, §6).
- **Naming:** keep the existing numeric-prefix convention the markers already
  use (`0002_phase3b`, `0003_sprint5`). Suggested first revision id:
  `0001_baseline` representing the full current schema (see §4 for why one
  baseline, not a replay of history). Future revisions continue the sequence.
  Decide and document whether revision ids are hand-chosen slugs (recommended,
  matches markers) or Alembic's random hashes.
- **Where migrations run:** initially **not** at app startup. Keep the
  lifespan sequence as-is during transition (§5); run Alembic explicitly
  (`alembic upgrade head`) as a deploy/operator step. Only after the manual
  migrator is retired should the owner decide between (a) explicit
  operator-run migrations, (b) startup-run `alembic upgrade head`, or (c)
  startup check that fails fast if the DB is not at head. Each has different
  failure modes in Docker (§8); this is an owner decision (§9).

## 4. Baseline strategy for existing databases

Existing deployments already have the full current schema, produced by some
combination of `create_all()` + `upgrade_phase3b()` + `run_sprint5_migrations()`.
Replaying that history as Alembic revisions and running them against such a
database would fail (tables/columns already exist) or, worse, half-apply.

Recommended approach — **single baseline + stamp**:

1. Generate `0001_baseline` from the current models (`Base.metadata`) so its
   `upgrade()` creates the complete current schema on an empty database:
   all tables in §2.3 with their indexes and constraints. Hand-review the
   autogenerated revision against `_NEW_TABLES`, `_S5_TABLES`, `_INDEXES`, and
   `CRITICAL_UNIQUE_INDEXES`: autogenerate from models will not reproduce
   DDL-only objects (marker tables — intentionally excluded; any index that
   exists only in `_INDEXES`/Sprint 5 DDL and not on the models must be added
   to the baseline explicitly or added to the models first). This review is
   also where model/DDL drift (§1) gets found and fixed — in the models or
   the baseline, deliberately, not silently.
2. **Fresh database:** `alembic upgrade head` runs the baseline and creates
   everything; `alembic_version` records `0001_baseline`.
3. **Existing database (already manually migrated):** do **not** run the
   baseline DDL. Instead run `alembic stamp 0001_baseline` (or `stamp head`
   while baseline is head), which only writes the `alembic_version` row and
   executes no schema DDL. From then on, `alembic upgrade head` applies only
   newer revisions.
4. **Detecting which case a database is in** — never guess from file existence
   alone. Before stamping, verify the schema actually matches the baseline:
   - Marker check: `phase3b_migration_marker` contains `0002_phase3b` and
     `sprint5_migration_marker` contains `0003_sprint5`. Necessary but not
     sufficient (markers record that the migrator ran once, and the migrator
     is additive over time — an old database may have markers but lack later
     `_EXTRA_COLUMNS` such as `inventory_snapshots.truncated` if it has not
     booted a recent build; booting the current build once, which runs the
     idempotent migrators, converges it).
   - Schema check: compare the live schema against `Base.metadata` (Alembic
     autogenerate diff / `alembic check` if the pinned version supports it,
     or a small script using SQLAlchemy inspection: table set, column names
     and types per table, index column sets). Stamp only if the diff is empty
     apart from the known exclusions (marker tables, `alembic_version`).
   - If the diff is non-empty: stop. Either boot the current app build first
     (manual migrators converge additive gaps), or fix the baseline/models if
     the diff is drift, or reconcile the database manually. Do not stamp a
     database whose schema does not match the baseline — every later revision
     would then be built on a false premise.
5. Keep the marker tables after stamping. They are historical evidence and
   `assert_provisioning_readiness()` reads `sprint5_migration_marker`; removing
   them is a separate, later decision (§9), not part of baselining.

Alternative considered — replay history as `0001` (pre-Phase-3B schema) +
`0002_phase3b` + `0003_sprint5` mirroring the markers: more faithful history
and lets very old databases upgrade through Alembic alone, but requires
reconstructing the pre-Phase-3B schema accurately (it exists only implicitly,
in the legacy-DB test fixtures) and re-implementing backfills
(`enrollment_status='ENROLLED'`, `environment='PRIVATE'`, `intent='enroll'`,
`claim_generation=0`, `revocation_revision=0`, …) as data migrations. Worth it
only if the owner knows of deployments still on a pre-Phase-3B schema that
cannot simply boot the current build first. Owner decision (§9); the stamp
approach is the default recommendation.

## 5. Step-by-step transition

Each step is a separate, reviewable PR; the app must remain deployable after
every step.

1. **Add dependency + scaffolding (no behaviour change).** Pin `alembic` in
   `backend/requirements.txt` (+ `constraints.txt`), add `backend/alembic.ini`
   and `backend/alembic/env.py` per §3, with marker-table exclusions. Nothing
   imports Alembic at runtime yet. Verify `alembic heads` / `alembic history`
   run and `env.py` resolves the same database file as the app for both
   default and `NIMBUSOPS_DATABASE_URL`-overridden settings.
2. **Baseline revision.** Add `0001_baseline` per §4 step 1, hand-reviewed
   against the DDL dictionaries. Add tests (§6): upgrade-from-empty produces
   a schema matching `Base.metadata` and passing the existing migration test
   assertions; autogenerate against a baseline-upgraded DB is empty.
3. **Stamp existing databases (operator procedure, documented).** Write the
   runbook (backup first — see `docs/BACKUP_RESTORE.md`; verify markers;
   schema-diff check; `alembic stamp 0001_baseline`; verify
   `alembic current`). Trial it on a copy of a real database before any live
   one (§6). No code change in the app yet; startup still runs
   `create_all()` + both manual migrators, which remain harmless no-ops on a
   stamped database.
4. **Dual-run period.** For at least one release cycle: schema changes are
   made **only** as new Alembic revisions (never by extending
   `_NEW_HOST_COLUMNS`/`_S5_TABLES`/etc.), while the manual migrators still run
   at startup as a safety net for not-yet-stamped databases. Rules during
   dual-run: new revisions must be additive and idempotent-safe against a
   database the manual migrator may also have touched; `create_all()` stays
   (it only creates missing tables). Document in `CONTRIBUTING.md` that
   `migrations.py` is frozen except for bug fixes.
5. **Cut over startup.** Once every known deployment is stamped and at head:
   remove `upgrade_phase3b()` and `run_sprint5_migrations()` calls from
   `lifespan` in `backend/app/main.py`, and decide the fate of `create_all()`
   (recommended: remove it too, so a fresh database is created by
   `alembic upgrade head` only — otherwise `create_all()` can create tables
   ahead of revisions and mask a forgotten migration; if kept for dev
   convenience, gate it explicitly). Decide startup behaviour per §3
   (explicit operator step vs startup upgrade vs fail-fast head check).
   Update Docker/entrypoint docs accordingly (§8).
6. **Retire the manual migrator.** Delete the DDL dictionaries and migrator
   functions from `backend/app/core/migrations.py`, keeping
   `assert_provisioning_readiness()` / `critical_index_issues()` (move them if
   the module is removed). Decide whether marker tables are dropped by a
   dedicated revision or left in place (§9). Update
   `backend/tests/test_migration.py` and
   `backend/tests/provisioning/test_schema_migration.py` to test the Alembic
   path (keep the legacy-backfill survival assertions as baseline/stamp tests
   where they still apply). Update the docs that record the O7 deviation
   (`docs/PHASE3B_FINAL_ACCEPTANCE.md`, `docs/PHASE3B_VERIFICATION.md`,
   release-readiness docs) to point at the new mechanism — as historical
   records they should be annotated, not rewritten.

## 6. Testing

Minimum bar before cut-over (step 5), all against throwaway SQLite files:

- **Upgrade from empty:** `alembic upgrade head` on a nonexistent/empty DB;
  assert table/column/index/unique-constraint parity with `Base.metadata`
  (reuse the assertions in `test_schema_migration.py`, e.g.
  `test_table_columns_match_contract`, `test_unique_constraints_present`,
  `test_required_indexes_exist`) and that the app boots against it.
- **Upgrade from a copy of an existing database:** take a copy of a real,
  manually-migrated DB (and, separately, the legacy fixtures used by
  `test_legacy_db_backfill_and_davidlab_survival` after booting the current
  migrators on them); run the §4 detection + `stamp` procedure; assert row
  counts and existing rows are unchanged (the
  `test_existing_rows_byte_identical_except_new_defaults` standard), then
  `alembic upgrade head` is a no-op at baseline.
- **Autogenerate cleanliness:** after baseline upgrade and after stamping a
  converged existing DB, autogenerate produces an empty diff (excluding marker
  tables). This is the drift detector; wire it into CI if feasible.
- **Downgrade:** `alembic downgrade base` on a scratch DB upgraded from empty,
  then `upgrade head` again; assert schema parity both ways. Downgrade of the
  baseline drops all tables — it is a scratch/CI operation, never a production
  rollback (§7). Each future revision must ship a tested `downgrade()` or an
  explicitly documented irreversible step.
- **Batch-mode exercise:** a throwaway test revision that alters a column
  (e.g. type or nullability) on a table with FK references, proving
  `render_as_batch=True` rebuilds work with `PRAGMA foreign_keys=ON` and data
  survives.
- **Existing suite:** `backend/tests/test_migration.py` and
  `backend/tests/provisioning/test_schema_migration.py` keep passing at every
  step until deliberately updated in step 6; readiness fail-closed tests
  (`test_readiness_fails_closed_on_missing_unique_index`,
  `test_readiness_fails_closed_on_collision`) must pass throughout, since
  readiness is independent of the migrator.
- **Wrong-database guard:** a test or documented check that `env.py` with a
  relative `sqlite:///./` URL targets the same file as
  `backend/app/core/db.py` regardless of the cwd Alembic is invoked from.

## 7. Rollback

- **Before cut-over (steps 1–4):** rollback is trivial — Alembic is not on the
  runtime path. Removing the dependency/scaffolding, or simply not stamping,
  returns to today's behaviour. A stamped database still works with the manual
  migrator (the extra `alembic_version` table is inert).
- **After cut-over:** prefer **roll-forward** (a new revision fixing the
  problem) over `alembic downgrade` in production, especially for any revision
  that backfilled or transformed data — downgrade cannot un-backfill
  `enrollment_status`-style values or restore dropped data.
- **Backup-first rule:** before `stamp`, before the first post-baseline
  `upgrade head` on a live DB, and before cut-over, take a database backup per
  `docs/BACKUP_RESTORE.md` and verify it restores. The backup, not downgrade,
  is the production rollback for schema incidents.
- **App/schema version skew:** during dual-run and after, an older app build
  booting against a newer schema must not corrupt data (additive revisions
  help here: old code ignores new columns/tables). Conversely a newer build
  against an older, unstamped DB must fail loudly (readiness/head check), not
  silently run against a missing column.

## 8. Risks

- **SQLite `ALTER TABLE` limits.** SQLite supports only a narrow set of
  alterations (add column with restrictions, rename table/column in modern
  versions, drop column in newer versions); changing types, nullability,
  defaults, or constraints requires a table rebuild. Batch mode
  (`render_as_batch=True`) automates rebuilds but they copy the whole table:
  on large tables (`telemetry`, `operation_events`, `host_events`) that means
  time, disk (WAL growth), and a write lock for the duration. Rebuilds also
  interact with FK references, indexes, triggers, and `AUTOINCREMENT`
  sequences — hence the §6 batch test. Check the SQLite version bundled with
  the deployment Python before relying on newer `ALTER` forms.
- **Existing data.** Backfills that were safe as idempotent `UPDATE`s at every
  boot become one-shot data migrations under Alembic; a wrong backfill runs
  exactly once and is then recorded as done. Legacy duplicates already block
  critical unique indexes today (`critical_index_issues()`); an Alembic
  revision adding a unique constraint will fail outright on such a database
  until an operator reconciles rows (which the project correctly never deletes
  automatically). Revisions must be tested against realistic legacy data, not
  only fresh schemas.
- **Model/DDL drift surfacing at baseline time.** The first autogenerate diff
  may be large (types, server defaults, index names, check constraints present
  in `_S5_TABLES` but maybe not on models, or vice versa). Budget review time;
  fixing drift may itself need a schema decision (which side is correct?).
- **Docker deployment.** If migrations move out of startup, the image
  entrypoint/compose flow must run `alembic upgrade head` (or the operator
  must) before the app serves traffic, with the database volume mounted and
  the same `NIMBUSOPS_DATABASE_URL`. Risks: two containers racing to migrate
  the same SQLite file (WAL + `busy_timeout` mitigate but do not serialize
  DDL safely — run migrations from exactly one place), a container starting
  against an unstamped legacy volume, and rollback of the image without
  rollback of the schema (§7 skew). Whatever is chosen must be reflected in
  the operator runbooks, not just code.
- **Relative-path footgun.** `database_url` relative paths are resolved
  against `backend/` by `db.py`; if `env.py` resolves them against cwd
  instead, Alembic will happily stamp/migrate a different (possibly new,
  empty) SQLite file while the app uses another. §3/§6 guard this.
- **Marker-table confusion.** Three version records will coexist during
  transition (`phase3b_migration_marker`, `sprint5_migration_marker`,
  `alembic_version`). Documentation must state which is authoritative at each
  step (§5) to avoid an operator trusting a marker after cut-over.

## 9. Decisions needed from the owner before execution

1. **Go / no-go and timing** — is Alembic wanted now, or only when the first
   non-additive schema change (or a PostgreSQL move) forces it?
2. **Baseline shape** — single `0001_baseline` + `stamp` (recommended, §4), or
   replayed history (`0001` + `0002_phase3b` + `0003_sprint5`) for very old
   databases? Are there deployments still pre-Phase-3B that cannot boot the
   current build first?
3. **Revision id convention** — hand-chosen numeric slugs continuing
   `0002_phase3b`/`0003_sprint5` (recommended) or Alembic hashes?
4. **Where migrations run after cut-over** — explicit operator/deploy step,
   startup `upgrade head`, or startup fail-fast if not at head? Who runs them
   in the Docker deployment, and how is single-runner enforced?
5. **Fate of `create_all()`** at cut-over — remove (recommended), keep, or
   dev-only gate?
6. **Fate of marker tables** — keep indefinitely as history, or drop via a
   later revision once readiness no longer reads
   `sprint5_migration_marker`?
7. **Downgrade policy** — must every revision ship a working `downgrade()`, or
   are documented irreversible revisions acceptable with backup-based
   rollback?
8. **Drift fixes** — when baseline review finds model/DDL disagreement, which
   side wins by default, and may the execution PR change models to match
   deployed DDL (or vice versa) without a separate schema-change review?
9. **Dual-run length** — how many releases between stamping known deployments
   (step 3) and removing the manual migrator from startup (step 5)?

## 10. Out of scope

- Any code, schema, or dependency change (this document is the deliverable).
- PostgreSQL migration itself — Alembic keeps that door open, but dialect
  differences in the existing DDL (e.g. `AUTOINCREMENT`, `PRAGMA`s) are a
  separate project.
- Data migrations beyond the backfills already performed by the manual
  migrator.
- Changing `assert_provisioning_readiness()` semantics.
