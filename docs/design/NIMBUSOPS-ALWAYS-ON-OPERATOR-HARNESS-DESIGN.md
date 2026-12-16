# NimbusOPS Always-On Operator Harness — Design

Status: **APPROVED 2026-11-28** (design and six approver decisions). This document authorizes no implementation, runtime change, CA change, Azure change, or product-code edit; a separate implementation plan and the listed execution gates still apply.

Baseline: branch `integration/full-mvp-rc`, commit `826f73a10281365fa4bb8f0246469b278f44022d`, working tree preserved (14 modified + 5 untracked files). Audit date: 2026-11-28.

Scope: local demo hardening only. Azure remains read-only; a migration plan is documentation only.

## How to read the status tags

| Tag | Meaning |
|---|---|
| `[EXISTING]` | Verified present at the baseline commit/runtime. |
| `[MISSING]` | Verified absent at the baseline commit/runtime. |
| `[PROPOSED]` | Design intent. Nothing is built or authorized by this tag. |
| `[UNVERIFIED]` | Assumption that must be tested in an isolated environment before implementation depends on it. |
| `[GATE]` | Requires explicit user authorization before any action. |

---

## 0. Approaches and decision (brainstorming record)

Three approaches were presented before any design was written:

1. **Operator harness first** — all hardening as operator-owned files under `scripts/p0/`, local demo only. Product code and the 14 uncommitted product changes stay untouched. Azure receives a migration plan only.
2. **Product-native** — certificate lifecycle, drift, tunnel and expiry state implemented inside backend/agent with API and tests. Larger diff; must re-pass the existing 503-test suite.
3. **Hybrid** — harness for supervision and PKI, small product observability additions.

**Chosen: approach 1.** Reason: the rehearsal runtime is operator-owned (`scripts/p0/`, `C:\tmp\nimbusops-p0\`), product code explicitly declares TLS and tunnel as operator responsibilities (`docs/SECURITY.md:88-92`, `docs/ARCHITECTURE.md:115-116`), the Azure boundary forbids touching an in-use host, and the 14 uncommitted product changes must not be disturbed.

Consequences accepted: this is not a product feature. Durability comes from operator scripts, state files, and Task Scheduler supervision on the Windows controller; guest supervision continues to rely on systemd. Product code is not changed, so product APIs will not expose certificate expiry, drift, or tunnel health; those live in harness state/logs.

Work size: **project** (full design). Builder check is part of producing this document; implementation only starts after approval and a separate plan.

---

## 1. Discovery and safety audit

### 1.1 Git and workspace `[EXISTING]`

- Branch `integration/full-mvp-rc`; SHA `826f73a10281365fa4bb8f0246469b278f44022d`.
- Modified: `backend/app/api/provisioning.py`, `backend/app/provisioning/registration.py`, `backend/app/provisioning/ssh.py`, `backend/tests/test_provisioning_ssh.py`, `backend/tests/test_target_registration.py`, `docs/ENV_REFERENCE.md`, `docs/archive/P0_LIVE_REHEARSAL_RUNBOOK.md`, `frontend/src/api/client.guard.test.ts`, `frontend/src/api/client.ts`, `frontend/src/api/provisioning.ts`, `frontend/src/lib/__tests__/errorGuidance.test.ts`, `frontend/src/lib/errorGuidance.ts`, `frontend/src/views/TargetRegistration.tsx`, `frontend/src/views/__tests__/target-registration.test.tsx`.
- Untracked: `docs/SELF_SERVICE_ADD_SERVER.md`, `scripts/onboarding/`, `scripts/p0/TUNNELS.md`, `scripts/p0/test-tunnels.ps1`, `scripts/p0/tunnels.ps1`.
- `git diff --check` clean apart from LF→CRLF warnings. All of the above are preserved; this design adds only a new file under `docs/design/`.

### 1.2 VM and controller runtime `[EXISTING]`

- Demo VM `running`, SSH `192.168.56.107:22`, user `ubuntuserver`, key-only, `StrictHostKeyChecking=yes`, pinned `known_hosts`, no password/keyboard-interactive/agent forwarding.
- Controller processes verified live: backend PID `17708` (`uvicorn backend.app.main:app --host 127.0.0.1 --port 53075`), worker PID `9620` (`python -m backend.app.provisioning.worker`), frontend PID `6696` (`vite --host 127.0.0.1 --port 53076 --strictPort`), TLS proxy PID `21620` (`C:\tmp\nimbusops-p0\demo-tls-v2\proxy-v2.py`).
- Listeners: `127.0.0.1:53075`, `127.0.0.1:53076`, `127.0.0.1:28443` present; `53077` absent because the reverse forward is not healthy.
- Guest has no `18080` or `28443` listener. Guest `curl https://127.0.0.1:28443/api/v1/health` fails with certificate-verification rejection.

### 1.3 Certificate chains, expiry, SANs, issuer relationships `[EXISTING]`

| Artifact | Subject / SAN | Not before | Not after | Fingerprint / hash |
|---|---|---|---|---|
| `C:\tmp\nimbusops-p0\demo-tls-v2\ca.pem` (demo CA v2) | `CN=NimbusOps P0 demo CA v2` | 2026-11-25T16:35:05Z | **2026-11-27T16:40:05Z** | SHA-256 `33:BD:43:5D:9C:75:FB:78:07:FA:82:33:2E:06:BA:F8:51:D4:B2:22:00:E1:90:14:B0:48:A4:9B:44:12:8E:7F`; file hash `ebbb4bb6929e7cf1e1342fd7fba24544165a36567b0f5ebeb06af6c740088e22` |
| `C:\tmp\nimbusops-p0\demo-tls-v2\server.pem` | `CN=127.0.0.1`, SAN `IP:127.0.0.1` | 2026-11-25T16:35:05Z | **2026-11-27T16:40:05Z** | SHA-256 `0D:7B:A5:B0:B7:98:C4:7E:88:20:BB:B1:11:A4:3B:30:0D:E0:62:C9:F6:9F:26:51:95:44:FB:24:48:B6:F4:AC` |
| `C:\tmp\nimbusops-p0\ca.pem` (legacy self-signed) | `CN=127.0.0.1` | 2026-11-25T07:49:49Z | 2026-11-27T07:54:49Z | SHA-256 `5B:8D:F3:EE:DB:A5:AD:48:7B:C7:C2:CE:5B:27:34:BD:2F:63:62:9A:77:1F:F0:18:DD:6E:0C:2B:29:06:A4:CC` |
| Azure `/etc/nimbusops-az01-ca.pem` | `CN=NimbusOps P0 demo CA v2` | 2026-11-25T16:35:05Z | **2026-11-27T16:40:05Z** | same fingerprint and file hash as demo CA v2 |

Both demo and Azure trust the same expired CA. CA v2 is self-signed; there is no Root/issuer hierarchy. `make_cert.py` only generates short-lived self-signed `127.0.0.1` certificates. No CA private key exists on the controller or either guest; renewal of the expired CA in place is impossible.

### 1.4 Trust bundles and consumers `[EXISTING]`

- Demo guest: `/etc/nimbusops-p0-demo-ca.pem` and `/etc/nimbusops-agent-demo/ca-bundle.pem`, both hash `ebbb4bb6…`; `/etc/nimbusops-agent/ca-bundle.pem`, hash `5b8c2e8deaf6657f75dd57cee3007e8a5b43473b5f000a378c78e4a345fd3b7e`.
- Azure guest: `/etc/nimbusops-az01-ca.pem`, hash `ebbb4bb6…`.
- Controller: `C:\tmp\nimbusops-p0\demo-tls-v2\ca.pem`; profile reference in `C:\tmp\nimbusops-p0\ssh-profiles.json` (`ubuntu-p0` → `/etc/nimbusops-p0-demo-ca.pem`).
- Consumers: agent TLS context (`agent/nimbusops_agent/tls.py:6-20`, connection-scoped PEM, rejects private keys, keeps hostname verification), installer `curl --cacert` (`backend/app/provisioning/ssh.py:423-495`), CA persistence (`deploy/prepare-ca.py:18-59`, `docs/TLS_TRUST_CONTRACT.md:9-17`), reverse-proxy TLS (`demo-tls-v2/proxy-v2.py`), browser trust store for `https://127.0.0.1:28443`.
- `[UNVERIFIED]` Whether every consumer accepts a multi-certificate bundle without ordering sensitivity. Must be proven in an isolated TLS handshake test before migration.

### 1.5 Component health `[EXISTING]`

- Backend, worker, frontend, proxy processes alive as in §1.2; dashboard `http://127.0.0.1:53076/`, backend `http://127.0.0.1:53075/`, origin `https://127.0.0.1:28443`; app URL `53077` unavailable.
- Both hosts `OFFLINE` in the product UI. Last telemetry: local `2026-11-27T04:55:31.212484Z`, Azure `2026-11-27T05:35:42.405543Z`. Guest agents `nimbusops-agent.service` and `nimbusops-agent-demo.service` are `active`; Azure `nimbusops-agent.service` is `active`.
- Tunnel reverse forward failed readiness; logs in `C:\tmp\nimbusops-p0\tunnel-logs\`. `scripts/p0/TUNNELS.md:3-6` marks `start`/`stop` as draft with PID-reuse and ownership gaps.
- Product health/reconciliation already present: `backend/app/main.py:25-62`, `backend/app/services/deployments.py:47-84`, `backend/app/provisioning/worker.py:44-95,229-345`, `backend/app/services/hosts.py:41-87,252-313`, `backend/app/api/agents.py:140-178`, `backend/app/core/config.py:32-60`; agent loops and backoff in `agent/nimbusops_agent/main.py:49-120,251-338` and `agent/nimbusops_agent/client.py:37-154`. These are application-level, not OS-level supervision.

### 1.6 Services, restart policies, persistent volumes `[EXISTING] / [MISSING]`

- `[EXISTING]` Guest systemd units with `Restart=on-failure`, `RestartSec=10`: `deploy/agent-install.sh:75-96`, `agent/nimbusops-agent.service.example:1-35`, `scripts/p0/admin-prepare.sh` generated `nimbusops-agent-demo.service`.
- `[EXISTING]` Controller Scheduled Task `DavidLab-Monitoring-Tunnel` is `Ready`; it does not supervise the P0 runtime.
- `[MISSING]` No controller supervisor, service wrapper, cron/timer, startup hook, or watchdog for backend, worker, frontend, proxy, or tunnel. `C:\tmp\nimbusops-p0\restore_runtime.py`, `restart_backend.py`, `restart_provisioning_runtime.py`, `reload_selfservice.py`, `reload_worker.py`, `activate_transition.py`, `ensure_tunnels.ps1` are manual one-shot operators. No persistent volumes beyond the SQLite DB file and loose state files.
- `[EXISTING]` Guest Docker daemon active; `docker ps` requires sudo (password required for `ubuntuserver`), so container inventory remains ADMIN-opt-in as designed.

### 1.7 Clock synchronization `[EXISTING] / [MISSING]`

- Guest: `systemd-timesyncd.service` active, `System clock synchronized: yes`, NTP active, UTC; demo system time `2026-11-28T03:04:37Z`, RTC `02:59:55`; current boot journal shows timesyncd start and successful contact with `2.ubuntu.pool.ntp.org`, no `Realtime clock jumped backwards` in this boot.
- Historical evidence in `docs/archive/FULL_MVP_DIAGNOSTIC_30M_2026-11-24.md`: drift `-156337` s and `-70246` s, `Realtime clock jumped backwards`, NTP packets `0`, no guest repair applied.
- `[MISSING]` Controller `W32Time` is `Stopped`, startup `Manual`. No drift monitor or pre-auth timestamp gate in the harness; product only rejects future `recorded_at` (`backend/app/api/agents.py:148-170`) and stores skewed timestamps with a documented limitation (`backend/app/services/hosts.py:269-274`).

### 1.8 Shared CA with Azure `[EXISTING]`

Confirmed: Azure CA file hash equals demo CA v2 hash `ebbb4bb6…`. Azure host `c95d300f-cc2a-4fc3-9513-552b50f2d666`, target `065758e7-622f-4ed2-ad52-7985083122b4`, install job `9587f49c-fd42-4875-8769-844a32928ea2`, profile `david-azure`, mode `telemetry-only`. No Azure change has been made.

### 1.9 Safety constraints `[GATE]`

Preserve demo identity (`192.168.56.107:22`, `ubuntuserver`, machine ID `aad2ec2ba41a4093ba48bf984d1d9f2d`, instance `demo`); no replacement VM, reinstall, snapshot restore, teardown, CA removal, privilege revocation, or intentional tunnel shutdown. No product write APIs, fabricated evidence, queue injection, manual `docker run`, hidden enrollment, duplicate registration, or hostname change. Strict SSH and TLS as in the objective; no `curl -k`. Docker sudo remains separate host-scoped ADMIN opt-in; no `NOPASSWD: ALL`, socket changes, or broad grants. User personally runs preflight and `Confirm installation`. Do not infer installer exit from SSH `255` or token expiry; reconciliation requires `reconciliation_allowed=true`.

---

## 2. Permanent PKI architecture

### 2.1 Current state `[MISSING]`

No Root CA, no issuing CA, no automated issuance, no renewal scheduler, no atomic replacement, no lifecycle state. Only short-lived self-signed generation (`make_cert.py`) and manual rotation guidance (`docs/TLS_TRUST_CONTRACT.md:50-56`). The only x509 generation in product code is test-only (`agent/tests/test_tls_handshake.py:18-47`).

### 2.2 Proposed hierarchy `[PROPOSED]`

| Tier | Lifetime | Storage | Key handling |
|---|---|---|---|
| Offline Root CA | 10 years | `%USERPROFILE%\.nimbusops-pki-root\` — protected directory outside repo, runtime and `C:\ProgramData`; opened only for the controlled issuing-CA ceremony | `[ACCEPTED 2026-11-28]` Process-offline, not air-gapped: root key is encrypted at rest with operator-only ACL, never loaded by supervisor/backend/proxy/agent, never logged. This supersedes the earlier "never on controller" wording. |
| Issuing / intermediate CA | 3 years | `C:\ProgramData\NimbusOps\always-on\pki\issuing\`, ACL restricted to the operator account | PEM key `0600`-equivalent ACL, never in Git/API/logs; encrypted backup with the same scheme as §7 |
| Server certificate | 90 days | `...\pki\issued\server\`, SAN `IP:127.0.0.1`, CN `127.0.0.1`, full chain to issuing CA | Issued by issuing CA; renewed at 30 days |
| Agent X.509 certificates | **Out of scope** | No client certificate exists in the agent design (`agent/nimbusops_agent/tls.py:6-20` verifies server CA only; identity is `host_id` + token) | Approach 1 must not add client-cert issuance: it would require product TLS changes and a non-duplicating delivery path. Agents receive updated **CA bundle files only**, or re-enroll through the existing token flow when explicitly authorized |

Rationale: 10-year root avoids re-trust events; 3-year issuing CA bounds intermediate exposure; 90-day leaves limit leaf compromise window; 30-day renewal gives two renewal attempts before expiry. `[MY CALL]` Agent-side leaf certificates are excluded from this design; bundle refresh is the only agent-side PKI action, so no duplicate registration or hidden enrollment is introduced.

### 2.3 Migration from expired CA v2 `[PROPOSED]`

- Never generate a new CA on restart and never discard CA v2 without migration planning.
- Build the new bundle as **old CA v2 first, then new issuing CA**; server presents `server → issuing → (root optional)` and includes the IP SAN.
- Distribution order: (1) write new trust bundle to demo guest atomically, (2) verify `openssl verify` and live TLS from guest with verification on, (3) atomically swap controller server cert/key, (4) reload proxy, (5) verify `https://127.0.0.1:28443/api/v1/health` from guest and browser, (6) only then consider retiring old CA — retirement is a separate `[GATE]` action and out of scope here.
- `[UNVERIFIED]` Agent trust loader must be proven to accept the two-CA bundle and still reject a cert signed by an untrusted CA and a hostname mismatch.
- Azure: no certificate, trust bundle, or service change. The migration plan will describe a later, separately authorized per-host CA with its own trust bundle; §8.

### 2.4 Key protection `[PROPOSED]`

- Private keys outside the Git worktree and outside `C:\tmp` loose assets; no private key printed by any harness command, stored in state JSON, or sent to any API.
- Strict ACLs, encrypted at rest, tested restore. Public CA files remain root-owned `0644` on guests as the existing contract requires.

---

## 3. Automatic certificate lifecycle

### 3.1 Current state `[MISSING]`

No lifecycle manager, expiry inspection, threshold alerts, chain pre-validation, atomic swap, reload orchestration, post-reload TLS check, rollback, or lifecycle event log. Renewal does not survive reboot because nothing is scheduled.

### 3.2 Proposed manager `[PROPOSED]`

Operator-owned Python module under `scripts/p0/always_on/cert_lifecycle.py`, driven by the supervisor (§4) and the approved Task Scheduler entry (At startup + 1-minute watchdog repetition; §10):

1. **Inspect** expiry of issuing CA and server cert every 6 hours using local `openssl x509 -noout -enddate` (Git-bundled OpenSSL path) or `cryptography.x509` (already installed, version `50.0.1`). Record `days_remaining` in state.
2. **Thresholds**: renew at `≤30` days, alert at `≤14` and `≤7` days. Alerts are state events and log lines; no external notification channel is assumed.
3. **Verify before activation**: check issuer chain, validity window, SAN `IP:127.0.0.1`, and that the key matches the cert. Fail closed if the controller clock is unsynchronized (§6).
4. **Atomic replace**: write candidate to a staging directory, then swap directory/junction in one operation; keep previous version in `...\pki\previous\`.
5. **Reload**: signal the proxy supervisor for graceful restart; no in-place edit of a running process. `[MY CALL]` A brief controlled listener gap during proxy restart is accepted for the local demo because `proxy-v2.py:84` loads cert paths only at startup; dual-process handoff is not built unless the approver requires zero-gap activation. The tunnel watchdog reconciles after the reload; this is not an intentional tunnel shutdown.
6. **Post-reload verification**: guest-side `curl --fail --cacert <bundle> https://127.0.0.1:28443/api/v1/health` and controller-side health check; both must pass with verification enabled.
7. **Rollback**: restore previous cert/key/bundle atomically and reload again on any failed verification, recording `ROLLBACK`.
8. **Event log**: append-only JSONL under `C:\ProgramData\NimbusOps\always-on\state\cert-events.jsonl` with timestamp, action, fingerprint before/after, result. No key material in events.
9. **Reboot survival**: state, certificates, and schedule live outside the repo; the Task Scheduler entry recreates the supervisor at logon.

### 3.3 Boundaries `[PROPOSED]`

Renewal of the issuing CA itself requires the offline root and is a manual `[GATE]` ceremony, not an automatic action. Automatic renewal applies to leaf server/agent certs. A renewal that would change trust on Azure is blocked by §8.

---

## 4. Self-healing runtime

### 4.1 Current state `[EXISTING] / [MISSING]`

`[EXISTING]` Application-level retry, reconciler, agent backoff, and systemd restart for the guest agent. `[MISSING]` Any controller-level automatic start, restart-on-failure, health check, backoff, escalation, crash-loop detection, graceful shutdown, or persistent logs for the seven monitored components.

### 4.2 Proposed supervision `[PROPOSED]`

A single operator supervisor `scripts/p0/always_on/supervise.py`, persistent logs/state in `C:\ProgramData\NimbusOps\always-on\`, started by Task Scheduler at controller startup and ticked every 1 minute under the local operator account with "run whether user is logged on or not" `[ACCEPTED 2026-11-28]`; creating the entries remains `[GATE]` at execution.

| Component | Health probe | Recovery action |
|---|---|---|
| Backend | `GET http://127.0.0.1:53075/api/v1/health` | Restart with existing argv/env; preserve DB |
| Worker | Process identity + job-queue liveness via read-only API | Restart worker only; no queue injection |
| Frontend | `GET http://127.0.0.1:53076/` | Restart Vite with `--strictPort` |
| Reverse proxy | `GET https://127.0.0.1:28443/api/v1/health` with pinned CA | Graceful restart of `proxy-v2.py`; cert rollback on TLS failure (§3) |
| Tunnel | HTTPS health through the reverse forward + SSH process ownership | Reconnect with backoff (§5) |
| Agent | Read-only SSH `systemctl is-active` plus fresh telemetry | Report and alert; do not restart guest unit without separate authorization |
| Telemetry pipeline | Fresh `last_seen_at`/`last_telemetry_at` from product API | Alert, correlate with tunnel/agent state; never fabricate telemetry |

Recovery policy: fixed health interval (30 s), exponential backoff starting at 5 s capped at 300 s, crash-loop flag after 5 restarts in 10 minutes, escalation to log/state alert instead of continued rapid restarts, graceful `SIGTERM`-equivalent stop before restart, persistent per-component state and logs. No infinite aggressive loops. No action that changes product statuses directly.

`[UNVERIFIED]` Graceful reload semantics for the Python proxy and for the SSH child on Windows; must be exercised in an isolated rehearsal before enabling automatic recovery on the live demo.

---

## 5. Tunnel resilience

### 5.1 Current state `[EXISTING] / [MISSING]`

`[EXISTING]` `scripts/p0/tunnels.ps1` (strict argv ownership, mutex, reverse health probe, `status|start|stop`, docs mark draft/status-only), `scripts/onboarding/reverse-origin.ps1`, `C:\tmp\nimbusops-p0\ensure_tunnels.ps1`, logs in `C:\tmp\nimbusops-p0\tunnel-logs\`, strict SSH argv in `backend/app/provisioning/ssh.py:129-167`. Product SSH explicitly clears forwarding, so tunnels are strictly operator-owned. `[MISSING]` watchdog, automatic reconnect, heartbeat, timeout, backoff, state reconciliation, stale-session cleanup, or post-reconnect health verification.

### 5.2 Proposed watchdog `[PROPOSED]`

`scripts/p0/always_on/tunnel_watchdog.py`, called by the supervisor:

- Heartbeat: probe `https://127.0.0.1:28443/api/v1/health` through the tunnel from the guest over strict key-based SSH, with connect timeout 8 s and total 15 s.
- Backoff: 5 s → 10 s → 20 s → … capped 300 s; reset after two consecutive healthy probes.
- Ownership: reuse the exact-argv/executable check from `tunnels.ps1`; never kill by PID alone (PID-reuse race documented in `scripts/p0/TUNNELS.md:3-6`). Stale sessions are identified by ownership and endpoint, not by age alone.
- Reconciliation: state file records desired endpoints (`53077` loopback forward and `18080`/`28443` reverse as previously approved), last success, failure count, and action taken; no implicit status change in the product.
- Recovery: after a simulated interruption, reconnect, verify guest health endpoint and browser app URL, then clear alert.
- `[GATE]` No intentional shutdown of the live tunnel; interruption testing only in isolated environment or with explicit authorization.

---

## 6. Clock reliability

### 6.1 Current state `[EXISTING] / [MISSING]`

Historical jumps `-156337` s and `-70246` s and `Realtime clock jumped backwards` are recorded in `docs/archive/FULL_MVP_DIAGNOSTIC_30M_2026-11-24.md`; NTP packets were `0` and no repair was applied. Guest timesyncd is currently synchronized. Controller `W32Time` is stopped. Product only checks future timestamps; harness has no drift gate.

### 6.2 Proposed controls `[PROPOSED]`

- Diagnostics read-only first: `w32tm /query /status`, `w32tm /stripchart /computer:<approved source> /samples:3`, guest `timedatectl`/journal search. No bypass of validation.
- `[ACCEPTED 2026-11-28]` Enable controller `W32Time` with `time.windows.com` and fallback `pool.ntp.org`; drift gate remains fail-closed (`UNSYNCHRONIZED` or offset `>60 s` or backwards jump blocks certificate operations). Applying the service change remains `[GATE]` at execution. Guest NTP is unchanged. Until the gate is executed the monitor reports `UNSYNCHRONIZED` and blocks; no bypass is added.
- Drift monitor in the supervisor: record controller/guest UTC offsets every 5 minutes; warn at `>5 s`, block certificate issuance/renewal and enrollment at `>60 s` or any detected backwards jump. Blocking means "fail closed with clear diagnostic", never "accept anyway".
- Timestamp gate for harness-driven certificate operations: compare controller time against guest time over SSH before issuing/activating a certificate; abort on disagreement beyond threshold.
- Clear diagnostics: state file and log include source, offset, threshold, and the exact blocked operation.

---

## 7. Persistence and backup

### 7.1 Current state `[EXISTING] / [MISSING]`

`[EXISTING]` SQLite DB (`demo.sqlite3`) survives manual restart via `restore_runtime.py`; documented online backup `src.backup(dst)` in `docs/BACKUP_RESTORE.md:6-17` with tests in `backend/tests/test_full_mvp_monitoring.py:188-219`; agent identity backup `0600` in `agent/nimbusops_agent/config.py:189-244`. `[MISSING]` scheduled backup, retention, encryption at rest, and verified restore of renewal/recovery state. `gpg` and `age` are not installed; Python `cryptography 50.0.1` is available.

### 7.2 Proposed persistence layout `[PROPOSED]`

All under `C:\ProgramData\NimbusOps\always-on\` (outside repo, survives reboot):

- `state\`: supervisor state, cert lifecycle state/events, tunnel state, drift state, recovery state.
- `logs\`: per-component logs, rotated.
- `pki\`: issuing CA, issued server cert, previous versions, public bundles.
- `backups\`: encrypted backup archives.
- `config\`: harness configuration (endpoints, thresholds, profile references); no secrets.

Product DB, job history, and inventory remain in the existing SQLite DB; harness only takes consistent online snapshots via `sqlite3.Connection.backup()`.

### 7.3 Encrypted backup and restore `[PROPOSED]`

- Use installed `cryptography` AESGCM with PBKDF2-HMAC-SHA256 salted key derivation; passphrase supplied out of band, never stored in repo/state/logs. `[ACCEPTED 2026-11-28]` Unattended nightly backups wrap the data key with Windows DPAPI under the operator account (native `crypt32.dll`, no new dependency); a distinct 32-byte recovery key is kept only in `%USERPROFILE%\.nimbusops-pki-root\recovery\backup-recovery.key` with operator-only ACL, never beside an archive, in ProgramData state, in Git, or in logs. Operator copies that key off-machine out of band.
- Nightly backup of DB snapshot, config, state, public CA bundles, and encrypted copy of issuing CA private material; retain 7 daily + 4 weekly archives.
- Restore drill in an isolated directory: decrypt, `PRAGMA integrity_check`, compare host/inventory counts, then restore only with explicit `[GATE]` authorization. Never delete existing data as part of a drill.
- No destructive cleanup without explicit authorization.

---

## 8. Azure and demo host boundaries

### 8.1 Current state `[EXISTING]`

Azure read-only audit completed: CA v2 expired, same hash as demo, agent active, clock synchronized. No Azure certificate, trust bundle, service, or listener was changed. Local demo is the only target for hardening.

### 8.2 Proposed boundary `[PROPOSED]`

- Phase order: stabilize local demo → prove 13 acceptance tests locally → write Azure migration plan only.
- Azure plan will assume its own issuing CA and trust bundle, an explicit cutover window, rollback criteria, and a separate authorization `[GATE]`. It will not assume shared issuing CA with demo.
- Any Azure action, including trust-bundle update or agent restart, is outside this design's authorization.

---

## 9. Acceptance tests (13)

All tests must use real evidence. Destructive tests run in an isolated environment; no live host teardown, CA removal, or intentional tunnel shutdown on the approved demo without separate authorization. Evidence files recorded under `C:\Users\user\AppData\Local\Temp\opencode\` with exact SHA and UTC timestamp. `[MY CALL]` Acceptance scope is the **local demo and an isolated controller-side copy**; Azure is excluded from the verdict because §8 forbids changing it. A verdict of `ALWAYS_ON_ACCEPTANCE_PASSED` applies to the local demo only and does not claim Azure health. The isolated environment is a copied runtime directory with separate ports/DB/state under a new operator-owned path; no second VM is assumed. Exact path and port allocation are left to the implementation plan.

| # | Test | Method (real) | Pass criteria |
|---|---|---|---|
| 1 | Normal runtime health | Probe backend/worker/frontend/proxy/tunnel/agent/telemetry via harness `status` | All seven report healthy with live PIDs/listeners `53075/53076/53077/28443` |
| 2 | TLS verification | Guest `curl --fail --cacert <bundle> https://127.0.0.1:28443/api/v1/health`; browser load with verification on | HTTP 200, no `-k`, chain and `127.0.0.1` SAN valid |
| 3 | Certificate renewal simulation | In isolated PKI copy, set clock/validity to cross 30-day threshold; run lifecycle manager | New cert issued, chain verified, state records renewal |
| 4 | Certificate replacement rollback | Inject intentionally invalid candidate cert in isolated copy | Rollback restores prior cert, post-reload TLS succeeds, `ROLLBACK` event recorded |
| 5 | Backend crash recovery | Terminate identified backend PID in isolated rehearsal, observe supervisor | Restart with backoff, health green, DB/state unchanged |
| 6 | Worker crash recovery | Terminate identified worker PID in isolated rehearsal | Worker restarts, no duplicate job dispatch, job history intact |
| 7 | Tunnel disconnection/reconnection | Interrupt tunnel in isolated environment | Auto reconnect with backoff, guest health and browser app verified, host not permanently OFFLINE |
| 8 | VM reboot persistence | Reboot isolated/demo VM with explicit authorization `[GATE]` | Controller logon supervision restores runtime; DB, jobs, inventory, renewal and recovery state survive |
| 9 | Clock drift detection | Inject controlled offset in isolated test | Threshold alert and certificate operation blocked; no bypass |
| 10 | Agent recovery | Stop guest agent in isolated rehearsal (or observe natural failure) | systemd restart + fresh heartbeat/telemetry; no re-enrollment duplication |
| 11 | Telemetry restoration | After tunnel/agent recovery, read product API | Fresh `last_seen_at`/`last_telemetry_at`, no fabricated rows |
| 12 | Browser application accessibility | Open `http://127.0.0.1:53076/` and `http://127.0.0.1:53077/` in browser | UI loads, fleet shows real status, no console auth/TLS errors |
| 13 | Backup and restoration | Encrypt backup, restore into isolated directory, integrity check | Decrypt succeeds, DB integrity check OK, counts match, original untouched |

`ALWAYS_ON_ACCEPTANCE_PASSED` requires all 13 plus the six mandatory categories (reboot, certificate lifecycle, network interruption, TLS verification, telemetry, recovery). Otherwise verdict is `PARTIALLY_HARDENED` or `BLOCKED` with explicit gaps.

---

## 10. Execution rules and approval gates

### 10.1 Rules `[EXISTING] constraints, [PROPOSED] compliance`

Incremental work; preserve unrelated changes and user data; no production; no Azure changes without authorization; no TLS verification bypass; no mocked success; real integration tests; record exact Git SHA and evidence; commit only coherent tested changes; no push or merge without authorization. User personally runs preflight and `Confirm installation`. Do not infer installer exit from SSH `255` or token expiry; reconciliation requires `reconciliation_allowed=true`.

### 10.2 Approval gates `[GATE]`

1. Design approval — **granted 2026-11-28**, with the six decisions recorded below.
2. Separate implementation plan via `writing-plans` — current deliverable; implementation still needs plan approval.
3. Execution gates still requiring explicit authorization at the time of action: creating the Task Scheduler entries; enabling/configuring `W32Time`; any CA/trust change; performing the root ceremony; any guest unit change; VM reboot; Azure action; any destructive test on the live demo; the controlled proxy-restart window during certificate activation.

### 10.3 Left to the builder after approval

Concrete file list, CLI interfaces, state schema, exact commands, test harness, phased rollout, and rollback runbooks. No product-code or runtime change is implied until those are planned and separately authorized.

---

## 11. Deliverable 1 — Current architecture audit

Satisfied by §1. Evidence: Git/SHA/status, process/listener snapshots, certificate dates/fingerprints/hashes, trust bundle paths, health probes, systemd inventory, clock state, Azure hash comparison. Coverage limits: no privileged guest Docker inventory (ADMIN opt-in), no CA private key present to inspect, no Azure write access.

## 12. Deliverable 2 — Root-cause report

`[EXISTING]` Confirmed cause of the current TLS, reverse-forward, and app-URL failure: CA v2 and server cert both expired at `2026-11-27T16:40:05Z`; expired CA is the sole trust anchor for both demo and Azure; no CA private key exists to renew in place. Guest-side TLS verification fails, reverse forward readiness fails, `53077` absent. `[UNVERIFIED]` Telemetry stopped earlier — local `2026-11-27T04:55:31Z`, Azure `2026-11-27T05:35:42Z`, roughly 11 hours before expiry — and historical clock skew makes timestamp ordering unreliable. A separate tunnel/telemetry fault is not excluded; a read-only diagnosis phase therefore precedes certificate work in the implementation plan. Contributing causes: no lifecycle manager, no controller supervisor, no tunnel watchdog, no drift gate, no encrypted backup. Service restarts alone cannot fix the TLS failure; the earlier "rotate CA" proposal was incomplete because it did not address hierarchy, migration, or persistence.

## 13. Deliverable 3 — Permanent PKI architecture

Design in §2. Artifact to produce after approval: PKI layout and validity policy document plus generator/verification scripts under `scripts/p0/always_on/`. Status: `[PROPOSED]`, not implemented.

## 14. Deliverable 4 — Implemented certificate lifecycle

Design in §3. Evidence to produce after implementation: state file, event log, renewal/rollback test results with fingerprints and UTC timestamps. Status: `[MISSING]` today.

## 15. Deliverable 5 — Self-healing runtime configuration

Design in §4. Evidence to produce: supervisor config, Task Scheduler definition, per-component logs and restart/backoff events. Status: `[MISSING]` today; guest agent systemd restart is `[EXISTING]`.

## 16. Deliverable 6 — Tunnel resilience implementation

Design in §5. Evidence to produce: watchdog logs, reconnect timeline, post-reconnect health and browser proof. Status: `[MISSING]` today; manual scripts `[EXISTING]`.

## 17. Deliverable 7 — Clock synchronization evidence

Evidence in §1.7 plus proposed monitors in §6. Current proof: guest synchronized, no current-boot jump entries, historical jumps documented, controller `W32Time` stopped. Status: monitoring `[MISSING]`, evidence baseline `[EXISTING]`.

## 18. Deliverable 8 — Backup and recovery evidence

Baseline in §7.1; design in §7.3. Current proof: online SQLite snapshot tested in the product suite; no encryption or scheduled restore drill. Status: encrypted backup `[MISSING]`.

## 19. Deliverable 9 — Acceptance test results

Plan in §9. Results table, evidence paths, and verdict to be produced only after real tests. Status: not started.

## 20. Deliverable 10 — Remaining blockers and verdict

Known blockers at design time: expired CA with no private key; no supervisor/tunnel watchdog/lifecycle manager/encrypted backup/drift gate; Azure unchanged and must stay unchanged; 14 uncommitted product changes must be preserved. Design was approved 2026-11-28, but at design time: `BLOCKED` for the always-on claim — no acceptance test has been run and no hardening has been implemented. A final verdict will be issued only after the 13 tests and the six mandatory categories produce evidence; otherwise `PARTIALLY_HARDENED` reflects partial work, and `ALWAYS_ON_ACCEPTANCE_PASSED` is reserved for full evidence.

---

## Approval checkpoint

Do not implement from this document. Approval of the implementation plan and the execution gates in §10.2 is required before any file is added under `scripts/p0/always_on/`, any scheduler/service change, any certificate or trust change, any VM reboot, or any Azure action.

### Builder-check calls made in this document

- Agent X.509 issuance is out of scope; only CA-bundle refresh and explicitly authorized re-enrollment are in scope (§2.2).
- Acceptance is scoped to local demo plus an isolated controller-side copy; Azure is excluded from the verdict (§9).
- A brief controlled proxy listener gap is accepted for local certificate activation; no dual-process handoff (§3.2).
- Read-only telemetry/tunnel diagnosis precedes certificate work because telemetry stopped before CA expiry (§12).
- The isolated environment is a copied controller-side runtime, not a second VM (§9).

### Accepted decisions — 2026-11-28

1. **Isolated environment:** local isolated copy with separate directory, DB copy and isolated test target; destructive/drift/rollback tests must not touch the live `192.168.56.107` state. Concrete paths/ports are fixed in the implementation plan.
2. **Task Scheduler:** local operator account, "run whether user is logged on or not", At startup trigger plus 1-minute repetition for the watchdog.
3. **Root CA ceremony:** `%USERPROFILE%\.nimbusops-pki-root\` with strict operator-only ACL, outside Git and runtime directories; process-offline rather than air-gapped.
4. **NTP:** enable controller `W32Time` with `time.windows.com` and fallback `pool.ntp.org`; keep the drift gate fail-closed on failed sync or excessive offset.
5. **Backup keys:** DPAPI for scheduled unattended backups, plus one distinct off-machine recovery key stored separately from every archive.
6. **Proxy activation:** accept a brief controlled `proxy-v2.py` restart with immediate TLS chain/SAN verification and automatic rollback on failure; no zero-gap handoff.

These decisions supersede earlier `[MY CALL]` defaults where they conflict.
