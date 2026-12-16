# NimbusOps Phase 2 — Live Demo Results (Stages C, D, E complete)

Date: 2026-11-09. Repo commit under test: `9a2095a` (main, includes PR #3).
Topology actually used: **SSH-tunneled loopback** (upgraded from the
Tailscale-bound plan for safety — see §2).

## 1. VERIFIED evidence

### Control plane (Windows, all loopback-only)
- Backend: uvicorn PID 12848 → `127.0.0.1:8010` (`/api/v1/health` → `{"status":"ok"}`; SQLite `backend/nimbusops.db`, 118,784 bytes).
- Frontend: Vite PID 14592 → `[::1]:5174` (5173 was occupied by an unrelated dev server; Vite auto-selected 5174; `/api` proxy verified to backend).
- SSH tunnel: PID 988, `ssh -N -R 8000:127.0.0.1:8010 david-lab`; remote listener verified as `127.0.0.1:8000` only (`GatewayPorts no` default confirmed on DavidLab).
- Unrelated local processes preserved untouched: uvicorn PID 2320 on 8000, Vite PID 14312 on 5173.

### Agent (DavidLab)
- Re-enrolled fresh: host_id `5ca406e8-ee64-4e67-80b3-3c95abdf44ce`, hostname `david-lab`, identity `~/.nimbusops/agent.json` (0600).
- Demo agent process: PID 1825805 (`~/projects/nimbusops/NimbusOPS/agent`, venv, log `~/nimbusops-agent-demo.log`).
- Heartbeat/telemetry verified ONLINE with real psutil values (e.g. cpu 3.8%, mem 59.1%, disk 12.7%).

### Operations (all via NimbusOps API; agent executed real Docker)
| Op | ID | Result | Evidence |
|---|---|---|---|
| DEPLOY | `c2466c7f-97b5-4b6a-a0a5-553ba16481eb` | QUEUED→RUNNING→SUCCEEDED (32 s) | container RUNNING; local HTTP 200; Windows→Tailscale HTTP 200 (`Server: nginx/1.27.5`) |
| STOP | `19ad0eb1-88ae-430f-9753-cc97b87ca2eb` | SUCCEEDED | `container_state=EXITED`; HTTP 000 from Windows; Docker `exited, code=0` |
| START | `30cfd92c-37e5-4ed5-82c6-03ae0d21a428` | SUCCEEDED | RUNNING; `http_ok=true`; HTTP 200 ×2 |
| STOP ×2 (dedup) | `40ff60e4-a05c-4cca-ba55-c5ede35e676f` | 2nd request `deduplicated=true`, same op id; single SUCCEEDED | EXITED; HTTP 000 |
| START | `c4869f06-ab53-4fc8-8941-bc860fa537ae` | SUCCEEDED | RUNNING; HTTP 200 |
| STOP (offline-queued) | `49b700dd-2968-4108-9d25-5420df0be9d4` | QUEUED while agent OFFLINE → claimed on reconnect → SUCCEEDED (queued 2 h 8 m, survived a harness restart) | EXITED; HTTP 000 |
| START | `32ee2f49-cfac-4d6b-96a7-a0b3b569a4e9` | SUCCEEDED | RUNNING; `http_ok=true`; HTTP 200 from Windows |

### Container truth (independently verified via `docker inspect`)
`nimbusops-nginx-demo-5ca406e8`: image `nginx:1.27-alpine`, `privileged=false`,
`Binds=[]`, `RestartPolicy=no`, ports `0.0.0.0:18080->80` (+IPv6), labels
`nimbusops.managed=true`, `nimbusops.deployment=d1870534-266e-4219-bbbd-8a3c5418c7f5`.

### Agent offline/reconnect
- Agent stopped gracefully by exact PID (`kill -TERM 1706821`); process confirmed gone.
- Host status transitions verified via API: ONLINE → (90 s) → STALE window → **OFFLINE** (600 s threshold; observed OFFLINE, not prematurely declared).
- Operation queued during offline window stayed QUEUED (durable SQLite), executed immediately on reconnect.

### SPECTRA protection (before/after)
`spectra-frontend` StartedAt `2026-11-08T07:23:08.554956095Z` and
`spectra-backend` StartedAt `2026-10-25T10:25:02.444944474Z`, restarts=0 —
**byte-identical** to the Stage A baseline. Container count 15 → 16 (exactly
the one demo container). No prune/volume/network/daemon changes anywhere.

## 2. FAILED / topology change
- Original approved topology (backend bound to Tailscale IP) was **rejected by the safety pre-check**: tailnet contains devices under other accounts (`mukhlisinfatah406@` online during demo, `devinevos09@`), and Tailscale **Funnel is enabled** on this Windows host (forwarding to an unrelated local node process on 20128). Reachability could not be proven demo-device-only → user approved SSH-tunneled loopback topology instead. Zero control-plane exposure resulted; the only tailnet-visible surface is the nginx workload port 18080 on DavidLab.

## 3. Findings (doc/code mismatches; no code changed during demo)
1. `docs/DEVELOPMENT.md:96` still documents host port 8080; code uses 18080.
2. `agent/nimbusops_agent/config.py:46` requires `NIMBUSOPS_AGENT_ENROLLMENT_TOKEN` on every start even when a valid identity exists — contradicts DEVELOPMENT.md §3 ("not needed again"). Worked around via env var; real fix needs a code change (with user approval).
3. `--once` does not exit for a freshly-enrolled agent (`agent/nimbusops_agent/main.py` run loop ignores `cfg.once` after first-run enrollment); agent hung and had to be killed by PID.
4. Working-tree notes: `frontend/src/lib/format.test.ts` untracked (Stage B leftover); backend `.env` created for demo (gitignored, contains enrollment token).

## 4. NOT TESTED
- Dashboard visual rendering (Vite serves 200 + API proxy verified, but no human/browser screenshot evidence this run).
- PORT_CONFLICT failure path; result-truncation path (payload too small); concurrent dedup race (single operator); claim-timeout reconciliation (Phase 3 scope).

## 5. Resource inventory awaiting Stage F cleanup decision
- DavidLab: container `nimbusops-nginx-demo-5ca406e8` (currently RUNNING, HTTP 200); agent PID 1825805; log `~/nimbusops-agent-demo.log`; identity `~/.nimbusops/agent.json`; clone `~/projects/nimbusops/NimbusOPS`.
- Windows: backend PID 12848 (:8010), frontend PID 14592 (:5174), tunnel PID 988, `backend/nimbusops.db`, `backend/.env`.
- Cleanup options: full removal (stop container+rm by exact name, stop agent, stop Windows processes) or keep running (access restricted: loopback + Tailscale-only workload port).
