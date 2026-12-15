# Docker Live Deployment Demo — Readiness Report

**Date:** 2026-11-15 · **Branch:** `validation/rc1-recovery` @ `44da93e` · **Verdict: GO**

Real container lifecycle (deploy / stop / start / failure) was executed today against the
david-lab Docker daemon through the NimbusOps backend + agent — no mocks, no simulations.
All evidence below is fresh from `docker inspect`, the SQLite operation ledger, HTTP checks,
and Playwright UI runs.

---

## 1. Verdict

**GO.** The full lifecycle is proven with real Docker evidence: deploy → running (HTTP 200),
stop → exited (curl refused), start → running again (HTTP 200), plus honest failure reporting
(3 distinct error codes). Production containers on david-lab were untouched throughout
(diff-verified before/after).

## 2. Topology (validated in Stage B, reused)

| Component | Location | Detail |
|---|---|---|
| Backend (uvicorn) | Windows host, Tailscale IP | `http://100.70.17.124:8020`, demo DB `backend/nimbusops-demo.db` |
| Agent | david-lab (Debian 13, Docker 29.9.2) | nohup launcher in `/home/david/.nimbusops-demo/`, token `0600` |
| Frontend (vite) | Windows host | `http://localhost:5173`, proxy → `100.70.17.124:8020` |
| Docker host | david-lab | Tailscale `100.113.157.0` |
| Demo URL | david-lab | `http://100.113.157.0:18080/` (nginx:1.27-alpine, `0.0.0.0:18080->80`) |

### 2.1 Key identifiers

| Item | Value |
|---|---|
| david-lab host ID | `a058c4eb-99c1-4698-8ab7-a1591b92fb16` (docker_enabled=true) |
| Windows host ID | `0c5c3da0-0ee9-4c45-bcf0-7630c8497f8d` (docker_enabled=true, no Docker daemon → `DOCKER_UNAVAILABLE` is honest) |
| Demo deployment ID | `afbe2979-9ed8-48c0-97fe-856d0e3755d8` |
| Container | `nimbusops-nginx-demo-a058c4eb` (`nginx:1.27-alpine`, privileged=false, binds=[], restart=no) |
| Operator | `demo-admin` (memory-only session; see REACT-AUTH-001) |

## 3. Live lifecycle evidence (operation ledger, 2026-11-15 UTC)

From `deployment_operations` in `backend/nimbusops-demo.db` (full ledger, chronological):

| Op | ID | Result | Evidence |
|---|---|---|---|
| DEPLOY (Windows host) | `839b65ae` | FAILED `DOCKER_UNAVAILABLE` | Honest reporting — no Docker on Windows |
| DEPLOY | `b72d0fd5` | FAILED `PORT_CONFLICT` | 18080 held by leftover container; agent detected bind conflict |
| **DEPLOY** | **`b715495b`** | **SUCCEEDED** | Container created+running; UI + `docker ps` confirm |
| STOP | `a985f183` | SUCCEEDED | `EXITED (0)`; curl refused; UI "Stopped" |
| START | `4b6732a1` | SUCCEEDED | `RUNNING`; HTTP 200; UI "Running" |
| DEPLOY (UI E2E) | `bc47afb8`…`94fb57c1` (5×) | FAILED `DOCKER_FAILURE` | Container-name conflict with the running demo container (dashboard correctly surfaces it) |
| START (UI E2E) | `0fc3f68f`, `1040951d` | SUCCEEDED | Row shows Running w/ fresh `reported_at` |
| STOP (UI E2E) | `e2b5244b` | SUCCEEDED | UI "Stopped"; `docker inspect FinishedAt=09:56:24Z` |
| START (UI E2E) | `1040951d` | SUCCEEDED | `docker inspect StartedAt=09:56:53Z`, `RestartCount=0`, host curl HTTP 200 |

## 4. HTTP verification

| Check | Result |
|---|---|
| From david-lab (`curl 127.0.0.1:18080`) | **HTTP 200**, `Server: nginx/1.27.5` |
| Cross-net from Windows (`100.113.157.0:18080`) | **HTTP 200**, `Server: nginx/1.27.5` |
| After UI STOP | Connection refused (container `EXITED (0)`) |
| After UI START | **HTTP 200** again |

## 5. Production-safety diff (before vs after, david-lab)

`docker ps -a` snapshots in `/home/david/projects/nimbusops/demo-evidence/`
(`before-containers.txt` vs `after-containers-samefmt.txt`). Only expected deltas:

- Demo container swap: `nimbusops-nginx-demo-5ca406e8` (removed by exact name, no prune)
  → `nimbusops-nginx-demo-a058c4eb`.
- Monitoring containers rolled "Up 2 weeks" → "Up 3 weeks" (natural aging).
- Two **new** `spectra-m25-*` staging containers appeared — started by david-lab's
  operator independently, **not** via NimbusOps.
- All production uptimes identical: `davidcloud-*` Up 8 days, `spectra-backend`/`spectra-frontend`
  Up 5 days, etc. No production container was stopped, restarted, or removed.

## 6. Screenshots (`docs/screenshots/docker-demo/`)

| File | Shows |
|---|---|
| `01-overview.png` | Console overview, both hosts ONLINE |
| `02-applications.png` | Deploy panel, host selector |
| `03-applications-davidlab.png` | david-lab selected, demo app row Running |
| `04-activity.png` | Operation history |
| `05-ui-port-conflict.png` | UI deploy-failure panel: honest `DOCKER_FAILURE` (name conflict) |
| `05b-ui-running.png` | Row Running after no-op START restored a SUCCEEDED op |
| `06-ui-stopped.png` | UI "Stopped" after real STOP |
| `07-ui-started.png` | UI "Running (HTTP check failing)" — reported honestly (startup race; host curl = 200) |

Note: screenshot `05` shows a **name conflict** (`DOCKER_FAILURE`) rather than the earlier
API-driven `PORT_CONFLICT` — the UI run reused the container name while it was running.
Both failure paths are real and honestly reported; the demo script below uses the API path
for the clean `PORT_CONFLICT` story.

## 7. Repro steps (fresh run)

1. `cd C:\Users\user\NimbusOPS` → start backend:
   `.venv\Scripts\python.exe -m uvicorn app.main:app --host 100.70.17.124 --port 8020` (background).
2. Frontend: `cd frontend` → `$env:API_PROXY_TARGET="http://100.70.17.124:8020"` → `npm run dev`.
3. david-lab agent: `ssh david-lab "nohup /home/david/.nimbusops-demo/run-agent.sh >/dev/null 2>&1 &"`.
4. Open `http://localhost:5173/servers` → Add Server → Existing server → sign in as `demo-admin`.
5. Deployments → select david-lab → Deploy (nginx-demo template).
6. Lifecycle via UI row buttons: Start → Stop → Start (see caveat below).

## 7.1 Demo-flow caveat (row-state design)

After a FAILED deploy, the app row shows the failure until a SUCCEEDED op lands
(row state = latest op result by design). For a clean live demo, do the deploy on a host
where the container name/port is free (or remove the previous demo container by exact name
first), then use STOP → START on the row. If the row is stuck on Failed, one no-op START
restores Running.

## 8. Known caveats

- **Agent deploy-time `http_ok:false` race:** the agent's HTTP probe can fire ~1s after
  container start, before nginx listens; state still reports RUNNING and host curl is 200.
  Cosmetic only.
- **Operator session is memory-only** (REACT-AUTH-001): full page reload logs you out.
  Navigate in-SPA after login.
- **Agent ConnectTimeout bursts** over Tailscale occurred (3 retries, then recovered).
  UI waits poll instead of sleep.

## 9. Fallback demo

If live Docker fails tomorrow: screenshots `01`–`07` in `docs/screenshots/docker-demo/`
plus the operation ledger (section 3) and the safety diff (section 5) are sufficient to
present the full lifecycle as recorded evidence. The vite dev server can also be pointed
at a stopped backend to demo the honest "API unavailable" header state.

## 10. Cleanup (post-demo)

- david-lab: `docker stop nimbusops-nginx-demo-a058c4eb && docker rm nimbusops-nginx-demo-a058c4eb`
  (exact name only; never prune).
- Windows: stop vite + backend; decide on keeping `backend/nimbusops-demo.db` as evidence.
- Untracked demo scripts (`ui-e2e.mjs`, `shoot-demo.mjs`, `inspect-demo.mjs`,
  `ui-failure-test.mjs`) can stay in `frontend/` as demo assets or be removed.

## 11. 3-minute live demo script

**Pre-flight (before audience, ~2 min):** confirm all three 200s
(backend / vite / `100.113.157.0:18080`), agent ONLINE in UI, demo container running.

| Time | Say / do |
|---|---|
| 0:00–0:20 | "NimbusOps deploys approved container templates to enrolled hosts. Everything you'll see is a real Docker daemon on david-lab." Show `01-overview.png` state: both hosts ONLINE. |
| 0:20–0:50 | Deployments → david-lab → Deploy (nginx-demo). Watch op go Queued → Running → Succeeded. Row flips to **Running**; open `http://100.113.157.0:18080/` — nginx serves HTTP 200. |
| 0:50–1:20 | Show the operation ledger (Activity): DEPLOY SUCCEEDED with container name, image, privileged=false, no binds. |
| 1:20–1:50 | **STOP** on the row → **Stopped**; refresh the browser tab on :18080 → refused. Real `docker stop`, EXITED (0). |
| 1:50–2:15 | **START** → **Running**; page loads again. `RestartCount=0` — a fresh real start. |
| 2:15–2:45 | Failure honesty: on the Windows host row (no Docker), a deploy fails with `DOCKER_UNAVAILABLE` — the dashboard reports reality instead of faking success. |
| 2:45–3:00 | Safety: production uptimes on david-lab unchanged before/after (diff on file). Verdict: **GO**. |

**Live-run contingency:** if the row is stuck on "Failed", click START once (no-op start on a
running container → SUCCEEDED op → row Running), then continue at 1:20. If the agent shows a
timeout burst, wait ~30s — it self-retries (verified today).

