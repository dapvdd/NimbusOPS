# NimbusOps Phase 2 — Readiness Report (approval gate)

Date: 2026-11-09. Executor: Crown AI (GLM-5.3 Flash). Scope: Stage A discovery + Stage B preparation only. No runtime state was created or changed; the only git action was a fast-forward of the stale local `main` to `origin/main`.

## 1. Git / repo state — VERIFIED

| Item | Value |
|---|---|
| Local `main` | `9a2095a` "Merge pull request #3 from dapvdd/feat/real-docker-validation" — fast-forwarded from stale `806dbe3` (ff-only, no divergence) |
| origin/main | `9a2095a`; PR #3 present (`d571d69` is an ancestor) |
| PR #4 | Also on main (`3d0a166`, PRD v2.0 docs) |
| Extra checkout | `C:\Users\user\Development\NimbusOPS-stageb` on `feat/real-docker-validation` at `d571d69` — left untouched |
| Working tree | Untracked only: `docs/STAGE_A_DAVIDLAB_AUDIT.md` (prior audit, preserved) and `frontend/src/lib/format.test.ts` (Stage B session artifact) |
| Tests at this commit | Stage B report: pytest **96 passed**, frontend **18 passed**, build clean |

## 2. Stage A — local repository — VERIFIED

- Code on main matches the Stage B validated topology: template `nginx-demo`, image `nginx:1.27-alpine`, **host_port 18080** in `backend/app/services/deployments.py:67` and `agent/nimbusops_agent/docker_exec.py:177`.
- Agent is outbound-only (poll/result protocol, no inbound ports); containers named `nimbusops-nginx-demo-<host_id[:8]>`, labels `nimbusops.managed=true` + `nimbusops.deployment=<id>`, `--restart no`, no mounts, no privileged, prefix `nimbusops-` enforced agent-side.
- Documented launch workflow (DEVELOPMENT.md): backend `uvicorn app.main:app --port 8000` from `backend/` using repo-root `.venv` (exists); frontend `npm run dev` on 5173, proxying /api to 127.0.0.1:8000 (node_modules present); agent via `python -m nimbusops_agent.main` with env config.
- Doc mismatch found (non-blocking): `docs/DEVELOPMENT.md` line 96 still documents host port 8080; code uses 18080. Docs-only fix, deferred pending approval.
- Frontend and backend run entirely on Windows (verified: `.venv` and `node_modules` present); agent runs on DavidLab — topology compatible.

## 3. Stage A — DavidLab remote — VERIFIED (read-only via ssh)

| Item | Value |
|---|---|
| Host | Debian 13 (trixie), kernel 6.12.113+deb13-amd64, bare metal, up 15 days, load ~1.0–1.3 |
| CPU / RAM / disk | 4 threads (i3 M 350 2c/4t) / 7745 MB total, 3193 MB available / 744 GB free of 905 GB |
| Docker | 29.9.2, reachable as david (docker group); 15 containers, 15 running, 0 stopped |
| NimbusOps residue | `docker ps -a --filter name=nimbusops-` → **0 containers** |
| SPECTRA baseline | `spectra-frontend` running since 2026-11-08T07:23:08Z, restarts=0, policy `unless-stopped`, publishes `100.113.157.0:8080->8080/tcp`; `spectra-backend` running since 2026-10-25T10:25:02Z, healthy, restarts=0 |
| Port 18080 | **Free** on DavidLab (no listener; 8080 is SPECTRA's; no conflict) |
| Tailscale | Windows `100.70.17.124` (verified locally via `tailscale ip -4`); DavidLab `100.113.157.0` per Stage B report (re-verify at Stage C) |
| Prior artifacts | `~/projects/nimbusops/NimbusOPS` clone + `.venv` and `~/.nimbusops/agent.json` identity from Stage B report (re-verify at Stage C before reuse) |

## 4. Proposed topology (Stage B preparation — nothing started)

```
Windows 100.70.17.124                          DavidLab 100.113.157.0
├─ backend: uvicorn 127.0.0.1:8000             ├─ agent: ~/projects/nimbusops/NimbusOPS/.venv
│    (SQLite backend/nimbusops.db =            │    python -m nimbusops_agent.main
│     persistent demo storage)                 │    outbound-only → 100.70.17.124:8000
├─ frontend: Vite dev 127.0.0.1:5173           └─ workload: nginx:1.27-alpine container
│    (proxies /api → 127.0.0.1:8000)               nimbusops-nginx-demo-<hostid8> on 18080
└─ browser → localhost:5173; HTTP check → http://100.113.157.0:18080/ over Tailscale
```

- Backend binds loopback only (not 0.0.0.0). Agent connects out to Windows Tailscale IP 100.70.17.124:8000 — this requires uvicorn to listen on the Tailscale interface. Prepared launch command: `uvicorn app.main:app --host 100.70.17.124 --port 8000` — Tailscale-interface-only binding, never 0.0.0.0. Browser uses localhost:5173 (dev proxy); agent uses the Tailscale IP. Both paths will be tested independently before enrollment.
- Workload: approved `nginx-demo` template only, host port 18080 (verified free).

## 5. Processes / resources to be created (upon approval)

| Resource | Identity | Where |
|---|---|---|
| Backend process | `uvicorn app.main:app --host 100.70.17.124 --port 8000` | Windows |
| Frontend process | `npm run dev` (Vite, port 5173) | Windows |
| Agent process | dedicated `python -m nimbusops_agent.main` (recorded PID) | DavidLab |
| Docker container | `nimbusops-nginx-demo-<host_id[:8]>`, image `nginx:1.27-alpine`, labels `nimbusops.managed=true`, `nimbusops.deployment=<id>`, `--restart no`, no mounts, non-privileged, `18080->80` | DavidLab |
| SQLite DB | `backend/nimbusops.db` (may be reused from Stage B for operation history; deletable to reset) | Windows |

Nothing else: no new networks, no volumes, no images pulled beyond `nginx:1.27-alpine` (already on DavidLab from Stage B), no systemd units, no firewall changes, no package installs.

## 6. Security exposure

- Mutation API: unauthenticated by design (documented trusted-local model, `docs/SECURITY.md`); mitigated by binding backend to the Tailscale interface only — reachable solely from tailnet devices, not the public internet.
- Enrollment: one-time token via `backend/.env` (`NIMBUSOPS_ENROLLMENT_TOKEN`); token stays out of logs and shell history; agent identity in `~/.nimbusops/agent.json` (0600).
- Frontend dev server on localhost only; CORS default (`http://localhost:5173`) unchanged.

## 7. SPECTRA safety baseline (captured this session, read-only)

`spectra-frontend`: running, StartedAt `2026-11-08T07:23:08.554956095Z`, restarts 0, policy `unless-stopped`, port `100.113.157.0:8080->8080/tcp`. `spectra-backend`: running (healthy), StartedAt `2026-10-25T10:25:02.444944474Z`, restarts 0. Docker daemon untouched; 15/15 containers running; zero `nimbusops-*` containers. Before/after comparison will be repeated at cleanup (Stage F).

## 8. Expected cleanup (Stage F, exact identities only)

1. Stop demo agent process (recorded PID, graceful).
2. `docker stop` + `docker rm` the demo container **by exact verified name and ID after checking its `nimbusops.*` labels** (or leave stopped if preferred).
3. Stop backend and frontend processes (recorded PIDs).
4. Preserve `backend/nimbusops.db` operation history as evidence; preserve agent identity file.
5. Re-run SPECTRA before/after comparison; diff must show no changes beyond the demo container lifecycle.
6. No prune commands, no volume/image/network deletion, no daemon changes.

## 9. Rollback

- Container: `docker rm -f nimbusops-nginx-demo-<name>` (label-verified first).
- Agent: kill recorded PID; delete `~/projects/nimbusops` and `~/.nimbusops` if full removal desired (needs separate approval).
- Backend state: delete `backend/nimbusops.db` (Windows-local).
- Processes: stop recorded PIDs on both machines.
- SPECTRA and all other services: never touched; no rollback required.

## 10. Unresolved risks

1. Shared Docker daemon with 15 production containers — mitigated by prefix enforcement, allowlisted template, fixed argv, label verification before any cleanup.
2. 3.2 GiB available RAM on a loaded 2-core host — nginx-demo footprint negligible (~25 MB image, low mem).
3. Backend bound to the Tailscale interface is reachable by any tailnet device — accepted (personal tailnet, trusted-local model documented); not exposed to the public internet.
4. Doc/code mismatch (DEVELOPMENT.md port) — cosmetic, deferred with approval.
5. If DavidLab's Tailscale IP or Windows firewall state changed since Stage B, agent connectivity will fail at Stage C — independent connectivity tests are planned before enrollment.

## VERDICT: READY — awaiting explicit approval to begin Stage C (start backend/frontend, enroll agent, create containers).
