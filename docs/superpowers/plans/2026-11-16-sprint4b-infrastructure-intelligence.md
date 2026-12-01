# Sprint 4B — Infrastructure Intelligence & Operations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add host capability discovery, a fleet summary, an alert center with dedupe/ack, remote-operation confirmations, a Windows agent startup mechanism, and telemetry graphs — without breaking enrollment, Docker ops, or any existing test.

**Architecture:** All new backend state rides the existing SQLite + create_all + hand-rolled idempotent migration pattern (`core/migrations.py`). Alerts are evaluated server-side inside the existing agent telemetry/heartbeat write paths (no new polling worker). Frontend additions follow the existing views pattern (typed `api` client + Testing Library tests with stubbed fetch). The agent gets a capabilities collector (psutil/docker CLI, all optional) and a Windows scheduled-task installer script.

**Tech Stack:** FastAPI + SQLAlchemy 2 + Pydantic v2 (backend), React 18 + Vite + Vitest + Testing Library (frontend), psutil + httpx + subprocess docker CLI (agent). No new runtime dependencies.

**Spec:** `docs/PRD.md` (FR-01..08, §19 security), `docs/PHASE3B_API_CONTRACT.md`, `docs/PHASE3B_THREAT_MODEL.md`, plus the Sprint 4B brief in this session (Features A–F).

## Global Constraints

- Python 3.12+, pinned deps in `backend/requirements.txt` — add NO new runtime dependencies (stdlib + psutil only).
- Backend env prefix `NIMBUSOPS_`, settings in `core/config.py` with safe defaults; every new setting documented in `.env.example` and `docs/ENV_REFERENCE.md`.
- Migrations are additive-only, idempotent, raw-SQL DDL in `core/migrations.py`, marker row appended (new revision `0003_sprint4b`).
- Sim isolation: `sim-*` host ids never reach real endpoints (server-side `_reject_simulated_host`, client-side `assertNotSimulated`). New endpoints inherit this.
- Roles: mutating endpoints require `require_operator(role="ADMIN")`; reads stay unauthenticated (trusted-local model, per `applications.py` docstring).
- Telemetry is REAL only — never fabricate or backfill simulated metrics; missing data renders as `—`/null, never zero.
- Docker mutations remain gated on `docker_enabled` per host + managed-prefix + approved-image allowlist.
- Frontend: no new npm dependencies; charts are inline SVG.
- Agent identity file stays at `~/.nimbusops/agent.json`; Windows installer must not store secrets in the task definition.
- Windows compatibility: PowerShell 5.1-compatible scripts; paths via `pathlib`.
- Commit style: conventional commits (`feat:`, `test:`, `docs:`), small and reviewable; run the relevant test file after each task.

## Review Focus

- **Telemetry gaps (disk percent 0 when a host reports between retention sweeps):** an alert must evaluate against the LATEST row per host, and a host with NO telemetry must never fire CPU/RAM/disk alerts. Test: `test_alerts.py::test_no_telemetry_no_metric_alerts`.
- **Alert storm on every heartbeat:** re-activating an already-ACTIVE alert must be a no-op (no duplicate row), and a recovered alert must re-arm. Tests: `test_alerts.py::test_duplicate_active_suppressed`, `::test_recovery_rearms`.
- **Ack semantics:** ACK must not delete history and must not suppress future distinct episodes; a VIEWER session must get 403. Tests: `test_alerts_api.py::test_ack_keeps_history`, `::test_viewer_cannot_ack`, `::test_realert_after_ack`.
- **Agent with psutil edge cases (containers/cgroups, disk mount missing):** capability collection must degrade to None per-field, never raise. Test: `agent/tests/test_capabilities.py::test_partial_failures_are_none`.
- **Unauthenticated access to new settings endpoint:** `GET/PUT /api/v1/alerts/settings` must follow the operator-session pattern; PUT is ADMIN-only. Test: `test_alerts_api.py::test_settings_requires_admin`.

---

### Task 1: Host capability discovery (agent collector + backend storage + API)

**Files:**
- Create: `agent/nimbusops_agent/capabilities.py`
- Modify: `agent/nimbusops_agent/main.py` (attach `capabilities` to heartbeat info)
- Modify: `backend/app/schemas/__init__.py` (extend `HeartbeatRequest`)
- Modify: `backend/app/services/hosts.py` (`touch_heartbeat` persists capabilities)
- Modify: `backend/app/models/__init__.py` (Host capability columns)
- Modify: `backend/app/core/migrations.py` (additive columns)
- Modify: `frontend/src/api/types.ts`, `frontend/src/views/HostDetail.tsx` (show capabilities)
- Test: `agent/tests/test_capabilities.py`, `backend/tests/test_host_capabilities.py`

**Interfaces:**
- Produces: `capabilities.collect_capabilities() -> dict` with keys `os_name, os_release, os_version, cpu_model, cpu_cores_logical, cpu_cores_physical, memory_total_bytes, disk_total_bytes, network_interfaces (list of {name, mac, ipv4[]}), docker_available (bool), docker_version (str|None), collected_at`. Every key always present; uncollectable fields are `None`/`[]`.
- Produces: heartbeat request may carry `capabilities`; backend persists onto `hosts` columns; `GET /api/v1/hosts/{id}` returns them via `HostOut.capabilities`.

- [ ] **Step 1: Write failing agent test** — `agent/tests/test_capabilities.py`: patch `psutil`/`platform`/`subprocess` in `capabilities` module; assert full dict shape when all sources work; assert per-field `None` when each source raises (partial failure tolerated); assert `docker_version` None when `docker version` exits non-zero.
- [ ] **Step 2: Run** `python -m pytest ../agent/tests/test_capabilities.py -v` from `backend/` (agent tests use `pythonpath = agent` per `agent/pytest.ini`). Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `capabilities.collect_capabilities()` using `platform`, `psutil.cpu_times/logical_count/physical count via cpu_count(False)`, `psutil.virtual_memory`, `psutil.disk_usage(psutil.disk_partitions()[0].mountpoint if partitions else "/")`, `psutil.net_if_addrs`, and the docker probe via `subprocess.run(["docker","version","--format","{{.Server.Version}}"], ...)` guarded by try/except → `None`. Windows-safe: no `/proc` assumptions.
- [ ] **Step 4: Run agent test.** Expected: PASS.
- [ ] **Step 5: Write failing backend test** — `backend/tests/test_host_capabilities.py`: enroll via `client.post("/api/v1/agents/enroll", ...)`, then POST `/api/v1/agents/heartbeat` with `capabilities` payload and agent headers (`tests/conftest.py::auth_headers`); assert `GET /api/v1/hosts/{id}` echoes capabilities; second test sends heartbeat WITHOUT capabilities → fields stay null (not fabricated).
- [ ] **Step 6: Run.** Expected: FAIL (schema rejects/ignores field).
- [ ] **Step 7: Implement backend** — add `Host` columns `os_name, os_release, cpu_model (String(255) nullable)`, `disk_total_bytes (BigInteger nullable)`, `network_interfaces_json (String(65535) nullable)`, `docker_available (Boolean nullable)`; extend `HeartbeatRequest` with optional `capabilities` (typed submodel with the exact keys above, all optional); persist in `touch_heartbeat` only when provided; add `capabilities` block to `HostOut`; add columns to `_NEW_HOST_COLUMNS` in `migrations.py` (nullable, no backfill).
- [ ] **Step 8: Run backend test + `python -m pytest tests/ -q`** (regression). Expected: PASS.
- [ ] **Step 9: Frontend** — extend `types.ts` `Host` with `capabilities` (nullable); in `HostDetail.tsx` InfoPanel "Host" add rows: OS (`os_name os_release`), CPU model/cores, disk total, Docker (`Available vX` / `Not available` / `—` when null). No test beyond existing views tests still passing; then run `npm test`. Expected: PASS.
- [ ] **Step 10: Commit** `feat: host capability discovery via agent heartbeat (Sprint 4B A)`.

---

### Task 2: Fleet summary endpoint (total/online/stale/offline/revoked + environments)

**Files:**
- Modify: `backend/app/services/hosts.py` (add `fleet_summary`)
- Modify: `backend/app/api/public.py` (add `GET /api/v1/fleet/summary`)
- Modify: `backend/app/schemas/__init__.py` (add `FleetSummaryResponse`)
- Test: `backend/tests/test_fleet_summary.py`

**Interfaces:**
- Produces: `hosts.fleet_summary(db) -> dict` with keys `total_hosts, online, stale, offline, revoked, private, public_cloud` (all ints; revoked counts hosts with `is_revoked` and they are excluded from online/stale/offline counts).
- Produces: `GET /api/v1/fleet/summary` → `FleetSummaryResponse` (unauthenticated read, consistent with `/hosts`).

- [ ] **Step 1: Write failing test** — seed 4 hosts via enroll+heartbeat manipulations (one ONLINE with fresh heartbeat, one STALE by backdating `last_seen_at` 5 min, one OFFLINE by backdating 1 h, one revoked via `DELETE /api/v1/hosts/{id}` as ADMIN using `tests/test_operator_auth.py` login pattern); `GET /api/v1/fleet/summary` must return `{total:4, online:1, stale:1, offline:1, revoked:1, ...}`; empty DB must return all zeros (never null).
- [ ] **Step 2: Run.** Expected: FAIL 404.
- [ ] **Step 3: Implement** — reuse `hosts.compute_status` per host (same thresholds, single settings read); count `environment` values; revoked excluded from status counts. Route in `public.py` with `response_model=FleetSummaryResponse`.
- [ ] **Step 4: Run + regression `python -m pytest tests/ -q`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: fleet summary endpoint with honest status counts (Sprint 4B B)`.

---

### Task 3: Alert engine (threshold eval on telemetry write, dedupe, re-arm, offline/stale)

**Files:**
- Create: `backend/app/models/alerts.py` (re-exported from `models/__init__.py`)
- Create: `backend/app/services/alerts.py`
- Modify: `backend/app/models/__init__.py`, `backend/app/core/migrations.py` (new tables + marker `0003_sprint4b`)
- Modify: `backend/app/core/config.py`, `backend/.env.example` (settings below)
- Modify: `backend/app/services/hosts.py` (`record_telemetry` calls the evaluator; heartbeat path calls offline/stale evaluator)
- Test: `backend/tests/test_alerts.py`

**Interfaces:**
- Produces: models `AlertSetting(id, metric ["cpu"|"memory"|"disk"], threshold_percent, enabled, updated_at)` (unique per metric) and `Alert(id, host_id FK, metric, value_percent, threshold_percent, state ["ACTIVE"|"RESOLVED"|"ACKNOWLEDGED"], first_triggered_at, last_triggered_at, resolved_at, acked_at, acked_by, UNIQUE(host_id, metric) WHERE state != "RESOLVED")` — enforced in code by the evaluator (SQLite cannot express the partial index portably; document instead).
- Produces: `alerts.evaluate_metric_alerts(db, host, latest: Telemetry) -> None` and `alerts.evaluate_connectivity_alerts(db) -> None` (call sites: end of `record_telemetry`; reconciler loop in `main.py` alongside `reconcile_timed_out_ops`).
- Produces: settings defaults seeded lazily on first read: cpu 90, memory 90, disk 90, all enabled. New settings: `alert_default_threshold_percent: int = 90`, `alert_offline_enabled: bool = True`.
- Dedupe rule: if an ACTIVE/ACKNOWLEDGED alert for (host, metric) exists, UPDATE its `last_triggered_at`/`value_percent` in place — never insert a second row. Recovery: value back under threshold → state RESOLVED (`resolved_at=now`), which re-arms the UNIQUE slot for the next episode.

- [ ] **Step 1: Write failing tests** — `backend/tests/test_alerts.py`:
  - `test_high_cpu_creates_active_alert`: enroll host, POST telemetry with `cpu_percent=95.0` → one ACTIVE alert row (query `Alert` via `db_session`).
  - `test_duplicate_active_suppressed`: send 95.0 twice → still exactly one row; `last_triggered_at` advanced on second write.
  - `test_recovery_rearms`: 95.0 then 50.0 → RESOLVED; then 95.0 again → a NEW ACTIVE row (old row untouched).
  - `test_no_telemetry_no_metric_alerts`: enroll + heartbeat only → zero metric alerts.
  - `test_offline_alert_fires_on_reconciler`: host with `last_seen_at` backdated past offline threshold → `evaluate_connectivity_alerts` creates one OFFLINE-type alert (`metric="offline"`); second pass does not duplicate; host returning (heartbeat) resolves it.
  - `test_threshold_change_applies_next_cycle`: PUT settings cpu→70 (via service function `alerts.set_threshold`), next telemetry 75.0 fires.
- [ ] **Step 2: Run.** Expected: FAIL (no module).
- [ ] **Step 3: Implement** models in `backend/app/models/alerts.py` + DDL in `_NEW_TABLES` (`alert_settings`, `alerts` with indexes `ix_alerts_host_state (host_id, state)`, `ix_alerts_first (first_triggered_at)`); seed defaults inside `alerts.get_settings_rows(db)` when the table is empty; wire call sites in `record_telemetry` (metric eval, wrapped in try/except that logs and never fails the telemetry write) and the reconciler loop (connectivity eval). Marker revision `0003_sprint4b`.
- [ ] **Step 4: Run + full regression.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: server-side alert engine with dedupe and re-arm (Sprint 4B C)`.

---

### Task 4: Alert API + Alert Center UI

**Files:**
- Create: `backend/app/api/alerts.py`
- Modify: `backend/app/main.py` (include router), `backend/app/schemas/__init__.py`, `frontend/src/api/client.ts`, `frontend/src/api/types.ts`
- Create: `frontend/src/views/Alerts.tsx`; Modify: `frontend/src/App.tsx` (route `/alerts`), `frontend/src/components/Sidebar.tsx` (nav link)
- Test: `backend/tests/test_alerts_api.py`, `frontend/src/views/__tests__/alerts.test.tsx`

**Interfaces:**
- Produces: `GET /api/v1/alerts` (query `state`: ACTIVE|RESOLVED|ACKNOWLEDGED, `limit` ≤500, default 100) → `{alerts: [...], count}`; `GET /api/v1/alerts/settings` → `{thresholds: {cpu, memory, disk}, alert_offline_enabled}`; `PUT /api/v1/alerts/settings` body `{thresholds: {cpu?, memory?, disk?}, alert_offline_enabled?}` (each 1–100 int) — GET unauthenticated, PUT `require_operator(role="ADMIN")`; `POST /api/v1/alerts/{id}/ack` ADMIN-only → acks an ACTIVE alert (idempotent on ACKNOWLEDGED, 409 on RESOLVED).
- Produces: frontend `api.listAlerts`, `api.getAlertSettings`, `api.putAlertSettings`, `api.ackAlert` + `Alert`/`AlertSettings` types.
- UI: `/alerts` view — threshold editor (three number inputs + Save, ADMIN-gated on `me()` role), table of alerts with state badges, Ack button (visible when `state==="ACTIVE"`), history shows resolved episodes; freshness via existing `formatAge`.

- [ ] **Step 1: Write failing backend tests** — `test_alerts_api.py`: `test_settings_requires_admin` (GET ok unauthed; PUT unauthed → 401; PUT as viewer → 403; PUT as admin → 200; threshold 0 or 101 → 422); `test_ack_requires_admin` (viewer 403); `test_ack_keeps_history` (ack leaves row, state ACKNOWLEDGED, `acked_by` set); `test_ack_idempotent_and_conflict` (ack twice → 200 then still ACKNOWLEDGED; ack a RESOLVED alert → 409 `INVALID_OPERATION`); `test_realert_after_ack` (ack → value drops → rises again → NEW ACTIVE row).
- [ ] **Step 2: Run.** Expected: FAIL 404.
- [ ] **Step 3: Implement** `alerts.py` router (schemas `AlertOut`, `AlertListResponse`, `AlertSettingsOut`, `AlertSettingsPut`); register in `main.py` after `host_lifecycle`.
- [ ] **Step 4: Run backend + regression.** Expected: PASS.
- [ ] **Step 5: Write failing frontend test** — `alerts.test.tsx` (stub `fetch` like `activity.history.test.tsx`): renders ACTIVE alert row with host + metric + value; Ack button calls `POST .../ack` and refetches; settings PUT fires on Save click; resolved alerts render in history section.
- [ ] **Step 6: Run** `npm test`. Expected: FAIL (view missing) → implement `Alerts.tsx`, route, sidebar link → PASS.
- [ ] **Step 7: Commit** `feat: alert center API and UI with ack and thresholds (Sprint 4B C)`.

<!-- CONTINUE-2 -->

---

### Task 5: Remote operations — restart/stop confirmation in UI + container inventory card

**Files:**
- Modify: `frontend/src/views/Applications.tsx` (confirm dialog for STOP/RESTART; per-host Docker inventory card)
- Modify: `frontend/src/api/client.ts` (add `getHostInventory`)
- Test: `frontend/src/views/__tests__/applications.confirm.test.tsx`

**Interfaces:**
- Consumes: backend `GET /api/v1/hosts/{id}/inventory` (exists), `POST /applications/{id}/stop|restart` (exist, ADMIN).
- Produces: `api.getHostInventory(hostId) -> HostInventoryResponse`; a `ConfirmDialog` component (`frontend/src/components/ConfirmDialog.tsx`) with props `{title, body, confirmLabel, onConfirm, onCancel}` rendering `role="dialog"` and type-to-confirm NOT required (simple confirm/close) — reused later for host revoke.

- [ ] **Step 1: Write failing test** — clicking Stop (and Restart) opens a dialog; Cancel does NOT call fetch; Confirm POSTs and then refetches operation status; inventory card renders container rows from stubbed `/hosts/{id}/inventory` and shows `—` when 404 `INVENTORY_NOT_FOUND`.
- [ ] **Step 2: Run** `npm test -- applications.confirm`. Expected: FAIL.
- [ ] **Step 3: Implement** `ConfirmDialog` + wire into Start? No — only destructive/disruptive actions: STOP and RESTART (START is non-disruptive per spec D); add inventory card to the host-scoped Deployments tab and the main Applications view (list all hosts' latest inventory via existing `/applications` + per-host fetch on selection).
- [ ] **Step 4: Run full `npm test`.** Expected: PASS (existing applications tests unaffected — Start button unchanged).
- [ ] **Step 5: Commit** `feat: confirmation for disruptive docker ops and inventory card (Sprint 4B D)`.

---

### Task 6: Agent reliability — credential-rejection UX + Windows startup mechanism

**Files:**
- Modify: `agent/nimbusops_agent/main.py` (AuthError during main loop → clear message + non-zero exit, already exits 3; add operator-action hint log line)
- Create: `agent/install-windows-task.ps1` (register scheduled task), `agent/uninstall-windows-task.ps1`
- Modify: `agent/README.md` if present else `docs/DEVELOPMENT.md` (agent startup section)
- Test: `agent/tests/test_main_authexit.py` (extends existing main-loop tests)

**Interfaces:**
- Produces: `install-windows-task.ps1 -ServerUrl http://host:8000 [-StateFile path] [-PythonExe path]` creating scheduled task `NimbusOpsAgent` with `New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Hours 0)` (zero = unlimited), action = the venv python running `python -m nimbusops_agent.main`, working dir = agent folder, trigger `At log on` + `On startup` equivalent (`-AtStartup` task trigger), run whether user is logged on NOT required for service-style tasks when using `SYSTEM` — script defaults to `-UserId "SYSTEM"` with `-RunLevel Highest` and documents the tradeoff (identity file then lives under `C:\Windows\System32\config\systemprofile\.nimbusops\`; `-AsCurrentUser` switch to install per-user instead).
- Semantics: on 401/403 the agent logs "credentials rejected — operator must rotate or re-enroll (host remains registered server-side)" and exits 3; systemd `Restart=on-failure` restarts but enrollment failure exits 2 and the service keeps restarting bounded by unit policy (documented).

- [ ] **Step 1: Write failing test** — `test_main_authexit.py::test_auth_rejection_exit_code_and_hint`: monkeypatch `Sender.send_heartbeat` to raise `AuthError`; assert `main.run(cfg)` returns 3 and the captured log contains "operator" hint (caplog).
- [ ] **Step 2: Run.** Expected: FAIL (hint line missing).
- [ ] **Step 3: Implement** the log line in `main.py` AuthError handler.
- [ ] **Step 4: Run agent suite `python -m pytest ../agent/tests -q`.** Expected: PASS.
- [ ] **Step 5: Create PS1 scripts** — no test harness for PS1 on CI; validate locally with `-WhatIf`-style dry run (`-DryRun` switch that prints the Register-ScheduledTask args and exits), syntax check via `powershell -NoProfile -Command "Get-Command -Syntax"` style parse (`[System.Management.Automation.PSParser]::Tokenize`).
- [ ] **Step 6: Commit** `feat: windows scheduled-task installer and auth-rejection hint (Sprint 4B E)`.

---

### Task 7: Resource analytics — time-range graphs + freshness indicator

**Files:**
- Create: `frontend/src/components/Sparkline.tsx` (inline SVG line chart, no deps)
- Modify: `frontend/src/views/HostDetail.tsx` (range selector 1h/6h/24h + graphs for CPU/RAM/Disk + freshness line)
- Modify: `frontend/src/api/client.ts` (`getHostMetrics(id, limit, before?)` already supports limit; add range→limit mapping)
- Test: `frontend/src/views/__tests__/analytics.test.tsx`

**Interfaces:**
- Produces: `Sparkline({points: {t: string, v: number}[], max?: number, label: string})` — pure SVG polyline, renders empty-state text when `< 2` points; scales to viewBox 100x30.
- Produces: range selector state in HostDetail mapping `1h→120, 6h→720, 24h→1440` points (limit clamp per API `le=1440`); freshness indicator reuses `ageSeconds(host.last_telemetry_at)` — shows "Live (updated Xs ago)" when age ≤ stale threshold communicated by API, else "Last updated Xm ago — STALE/No data" (no fabricated live-ness).
- Backend retention already bounds rows (`telemetry_retention_rows=1440` = 24h at 60s cadence); no API change needed.

- [ ] **Step 1: Write failing test** — stub metrics response with 3 points; assert 3 `<polyline>`/`<circle>` marks exist, labels CPU/RAM/Disk render, range buttons switch and refetch with `?limit=`, freshness text appears for old data.
- [ ] **Step 2: Run** `npm test -- analytics`. Expected: FAIL.
- [ ] **Step 3: Implement** Sparkline + range state in HostDetail (replaces HistoryTable for the monitoring tab; keep the table below graphs — table stays, graphs add on).
- [ ] **Step 4: Run full `npm test` + `npm run build` (tsc).** Expected: PASS.
- [ ] **Step 5: Commit** `feat: telemetry time-range graphs with freshness indicator (Sprint 4B F)`.

---

### Task 8: Docs, final regression, sprint report

**Files:**
- Create: `docs/SPRINT4B_REPORT.md`
- Modify: `docs/ENV_REFERENCE.md` (new settings), `docs/API.md` (new endpoints), `docs/ARCHITECTURE.md` (alert engine section)

- [ ] **Step 1: Full backend suite** `python -m pytest tests/ tests_integration/ -q` — record counts.
- [ ] **Step 2: Agent suite** `python -m pytest ../agent/tests -q` (from backend/) — record counts.
- [ ] **Step 3: Frontend** `npm test` + `npm run build` — record counts.
- [ ] **Step 4: Write `docs/SPRINT4B_REPORT.md`** — baseline commit `44da93e` on `validation/rc1-recovery`; features implemented vs deferred; files changed; DB/API changes; test evidence (real numbers); known limitations; security findings; next-session recommendations.
- [ ] **Step 5: Commit** `docs: sprint 4B report and reference updates`.


