# NimbusOps Phase 1 & 2 — Stage A: DavidLab Discovery & Safety Assessment

**Audit Agent:** GLM-5.3 Flash
**Mode:** Read-Only Audit
**Date:** 2026-11-09
**Repository:** `C:\Users\user\Development\NimbusOPS`
**Commit:** `806dbe3` (main, clean tree)
**Prior verification:** Python 93 passed / Frontend 27 passed / Build clean / Real Docker: not verified

---

## 1. Repository Baseline (observed)

| Item | Value |
|---|---|
| HEAD | `806dbe3` "Merge pull request #2 from dapvdd/feat/docker-deployment-mvp" |
| Ancestry | `806dbe3` <- `0fb03ef` (Phase 2 MVP) <- `f1c07e7` (PR #1 merge) <- `c9bd011` (Phase 1) <- `e7ca716` (foundation) <- `c30d51b` (initial) |
| Working tree | Clean (`git status --short` empty; branch `main` tracks `origin/main`) |
| Docs | `docs/PHASE1_VERIFICATION.md`, `docs/PHASE2_VERIFICATION.md` present |
| Agent runtime | Python 3.11+, psutil, httpx; Docker CLI optional; state `~/.nimbusops/agent.json` (0600) |
| Backend runtime | FastAPI + SQLite; env prefix `NIMBUSOPS_`; enrollment disabled (503) when token empty |
| Nginx template | key `nginx-demo`, image `nginx:1.27-alpine` (pinned + allowlisted), container port 80, **host_port 8080** (`services/deployments.py` L67) |
| Container naming | `nimbusops-nginx-demo-<host_id[:8]>` (`deployments.py` L109); `nimbusops-` prefix enforced agent-side (`docker_exec.py` L173) |
| Labels | `nimbusops.managed=true`, `nimbusops.deployment=<id>`; `--restart no`; no mounts, no privileged (`docker_exec.py` L190-198) |
| Agent protocol | Outbound-only: `POST /agents/commands/poll` -> execute -> `POST /agents/commands/{id}/result`; no inbound ports (`worker.py` L1-5) |
| CORS | default `http://localhost:5173`; `*` rejected (`core/config.py` L31) |
| app_url | `http://localhost:{host_port}/` (`deployments.py` L97-103) |
| result_json | truncated to 2048 chars (`deployments.py` L289) |
| Mutation auth | Application endpoints unauthenticated (trusted-local, documented `docs/SECURITY.md`; agent endpoints 401-guarded) |

## 2. DavidLab System Inventory (observed via `ssh david-lab`)

| Item | Value |
|---|---|
| OS | Debian GNU/Linux 13 (trixie), kernel `6.12.113+deb13-amd64` |
| Virtualization | **Bare metal** (`systemd-detect-virt` = none) — an old laptop |
| CPU | Intel Core i3 M 350 @ 2.27 GHz, 1 socket / 2 cores / 4 threads |
| RAM | 7.6 GiB total; **3.1 GiB available**; swap 3.8 GiB (1.3 GiB used) |
| Disk | `/` = 905 GB, 115 GB used, **744 GB free** (14%) |
| Uptime | 15 days; load avg 1.54 / 1.51 / 1.34 |
| Python | 3.13.5 + venv + pip 25.1.1 (repo-venv pattern supported) |
| User groups | david is in **docker** and **sudo** groups |
| KVM | `/dev/kvm` present (`crw-rw---- root:kvm`); no virsh/qemu/vboxmanage CLI found in PATH |

## 3. Docker Inventory (observed)

| Item | Value |
|---|---|
| Engine | 29.9.2; daemon reachable via `/var/run/docker.sock` (docker group) |
| Containers | 15 total, **15 running**, 0 stopped |
| Images | 18 (13 active); 8.2 GB |
| Volumes | 9 (8 active); 1.78 GB |
| Build cache | 70 entries, 1.27 GB reclaimable (NOT cleaned — forbidden) |
| Driver | overlayfs2 |
| NimbusOps residue | `docker ps -a --filter name=nimbusops-` -> **0 containers** |

## 4. SPECTRA Protection Baseline (observed; untouched)

| Item | Value |
|---|---|
| `spectra-frontend` | Up 10 h (running), project `spectra`, workdir `/home/david/projects/spectra`, restart=unless-stopped, no mem/cpu limits |
| `spectra-backend` | Up 2 w (**healthy**), same project/workdir, healthcheck curl -> `{"status":"healthy"}` |
| Network | `spectra_default` bridge, subnet `172.19.0.0/16` |
| **Port** | `spectra-frontend` publishes **100.113.157.0:8080 -> 8080/tcp** — host port 8080 is TAKEN |
| Restarts during audit | None (restart=unless-stopped policy intact; uptime continuous) |

Other active workloads (all preserved): nas-grafana (127.0.0.1:3000, TS :13000), nas-prometheus (127.0.0.1:9090, TS :19090), homelab-homepage (TS :3002), mammon-dashboard (TS :8765), davidcloud stack (127.0.0.1:8081; internal 3306/6379), netdata (TS :19999), node/blackbox exporters (internal), 3 telegram-bot containers (internal).

## 5. Network Findings (observed)

| Item | Value |
|---|---|
| Tailscale | Active on both machines |
| DavidLab TS IPv4 | `100.113.157.0` (linux, active; **direct** connection, no DERP) |
| Windows TS IPv4 | `100.70.17.124` (tuf-f15-david, windows) |
| DavidLab listeners | 0.0.0.0:22, :139, :445 (Samba); Tailscale-if: 443, 8443, 9443, 13000, 19090, 19999, 3002, 8080, 8765; loopback: 3000, 3100, 4096-4101, 631, 8081, 8642, 9090, 49152 |
| **Free candidate ports** | 18080 / 28080 free on all interfaces (8080 taken by SPECTRA) |
| Agent -> backend | Outbound-only poll protocol works across tailnet; agent needs only outbound HTTP to Windows :8000 |
| Backend -> agent | Nothing inbound required — protocol confirmed compatible |

## 6. Isolation Options Assessment

### Option A — Dedicated Ubuntu VM (KVM) — preferred, ONE blocker
- `/dev/kvm` exists, but **no virsh / qemu-system-x86_64 / virt-manager CLI found** — virtualization stack not installed.
- Installing packages = MUTATION (forbidden this stage) and adds load to a 2-core/7.6 GiB host already at load ~1.5.
- Feasible in principle (744 GB disk, 3.1 GiB RAM headroom for a 2 GiB VM), but tight: VM + its Docker + NimbusOps stack on 3.1 GiB available is risky alongside 15 containers.

### Option B — Dedicated Docker test environment on DavidLab — RECOMMENDED
- Docker socket shared (acknowledged risk, mitigated by: agent allowlist, `nimbusops-` prefix enforcement, fixed argv, no mounts/privileged, `--restart no`).
- Unique names guaranteed (0 existing `nimbusops-*` containers).
- Dedicated bridge network `nimbusops-test` creatable without touching existing networks.
- Port: **18080** (8080 is taken by SPECTRA frontend).
- Agent runs natively (venv) on DavidLab; backend runs on Windows; frontend on Windows; browser on Windows reaches backend via localhost:8000 and the deployed app via `http://100.113.157.0:18080/` (Tailscale).
- Resource footprint: nginx:1.27-alpine ~25 MB image, negligible RAM. Agent venv ~50 MB disk.

### Option C — External host — not needed if Option B is approved.

## 7. Phase 2 Limitation Review (code-inspected classification)

| # | Limitation | Classification | Basis (evidence) |
|---|---|---|---|
| 1 | Claimed ops remaining RUNNING indefinitely | **ACCEPTABLE FOR ISOLATED TEST** | Honest-by-design (`deployments.py` L9-12, PHASE2_VERIFICATION §9); recovery = re-request after terminal; only bites if agent dies mid-op (agent is under our control in the test) |
| 2 | Non-atomic concurrent deployment deduplication | **ACCEPTABLE FOR ISOLATED TEST** | Single operator + single agent in test = no concurrency race; SQLite serializes writes; dedup check-then-insert gap (`deployments.py` L167-177) is real but not exercisable in this test |
| 3 | SUCCEEDED accepted without adequate evidence | **ACCEPTABLE FOR ISOLATED TEST** | `CommandResultRequest` requires Literal status (`schemas/__init__.py` L219); agent only reports SUCCEEDED after `docker ps` confirms RUNNING (`docker_exec.py` L217-243); Stage B plan adds independent `docker ps` verification |
| 4 | Invalid JSON from result truncation | **ACCEPTABLE FOR ISOLATED TEST** | 2048-char truncation (`deployments.py` L289); nginx-demo result is ~70 bytes; backend tolerates undecodable JSON (returns result=None, `_op_out` L124-127) |
| 5 | Fixed host port 8080 | **MUST FIX BEFORE EXPOSURE** | **8080 is occupied by spectra-frontend on DavidLab** (observed). Deploy would fail PORT_CONFLICT. Fix: change template host_port to 18080 in `seed_templates` + docker_exec default + docs before Stage B |
| 6 | app_url assumes localhost reachability | **ACCEPTABLE FOR ISOLATED TEST** (cosmetic) | `app_url_for` returns `http://localhost:{port}/` (`deployments.py` L97-103); operator browser is on Windows, container on DavidLab — dashboard URL will be wrong but non-fatal; verify via `http://100.113.157.0:18080/` manually; code fix deferred |
| 7 | Unauthenticated browser mutation endpoints | **ACCEPTABLE FOR ISOLATED TEST** | Trusted-local documented (`applications.py` L1-6, SECURITY.md); test env is tailnet-private; CORS default restricts browser origins to localhost:5173; RBAC is Phase 5 per PRD |

No BLOCKERs among the seven, provided #5's port change is made in code before Stage B (a repo change, not a DavidLab mutation).

## 8. Proposed Real-World Test Procedure (Stage B plan — NOT executed)

Environment: Option B. Backend+frontend on Windows (already proven locally), agent+Docker target on DavidLab. Port 18080. Container `nimbusops-nginx-demo-<host_id[:8]>`.

**Pre-flight (code, on Windows, before any DavidLab touch):**
1. Edit `backend/app/services/deployments.py` L67: `host_port: 18080`.
2. Edit `agent/nimbusops_agent/docker_exec.py` L177 default: `18080`.
3. Update docs (DEVELOPMENT.md, PHASE2_VERIFICATION.md) port references.
4. Run full pytest + vitest; commit; push; verify remote SHA.

**SPECTRA before-snapshot (read-only, on DavidLab):**
```bash
docker ps -a --format '{{.Names}}\t{{.Status}}\t{{.Ports}}' | sort > /tmp/spectra-before.txt
docker inspect spectra-frontend spectra-backend --format '{{.Name}} {{.State.Status}} {{.State.StartedAt}}'
```

**Stage B sequence (each step: command -> expected -> safety):**

1. **Backend startup (Windows):** set `NIMBUSOPS_ENROLLMENT_TOKEN` in `backend/.env`; `uvicorn app.main:app --port 8000`. Expect `/api/v1/health` -> `{"status":"ok"}`. Safety: Windows-local only.
2. **Agent install (DavidLab, user-scoped, no sudo):**
   ```bash
   mkdir -p ~/projects/nimbusops && cd ~/projects/nimbusops
   git clone https://github.com/dapvdd/NimbusOPS.git && cd NimbusOPS
   python3 -m venv .venv && .venv/bin/pip install -r agent/requirements.txt
   ```
   Expect: venv created, deps installed. Safety: new files only under `/home/david/projects/nimbusops`; no packages installed system-wide.
3. **Enrollment (DavidLab):** `NIMBUSOPS_AGENT_SERVER_URL=http://100.70.17.124:8000 NIMBUSOPS_AGENT_ENROLLMENT_TOKEN=<token> .venv/bin/python -m nimbusops_agent.main --once`. Expect: identity stored in `~/.nimbusops/agent.json` (0600), host appears in dashboard. Safety: outbound-only; `--once` exits.
4. **Real telemetry verification:** run agent loop (or repeated `--once`); dashboard Overview shows DavidLab CPU/RAM/disk. Expect: `GET /api/v1/hosts/<id>/telemetry` rows with real psutil values.
5. **Docker availability:** `docker version --format '{{.Server.Version}}'` on DavidLab as david (docker group) -> `29.9.2`.
6. **Deploy from dashboard:** Applications view -> DavidLab host -> nginx-demo -> Deploy. Expect: 202 QUEUED; agent claims <=30 s; SUCCEEDED with `container_state: RUNNING`, `http_ok: true`.
7. **Container identity/labels:** `docker inspect nimbusops-nginx-demo-* --format '{{.Name}} {{json .Config.Labels}}'`. Expect: `nimbusops.managed=true`, `nimbusops.deployment=<id>`, image `nginx:1.27-alpine`, no mounts, no privileged.
8. **HTTP availability:** `curl -si http://127.0.0.1:18080/ | head -1` on DavidLab -> `HTTP/1.1 200 OK`; from Windows `curl -si http://100.113.157.0:18080/` -> 200.
9. **Stop:** dashboard Stop -> agent `docker stop` -> SUCCEEDED, state EXITED; curl -> connection refused.
10. **Start:** dashboard Start -> SUCCEEDED, RUNNING; curl -> 200.
11. **Failure-state:** stop the agent process, queue an op -> stays QUEUED then RUNNING after reconnect; or deploy a second time while in flight -> `deduplicated: true`. Optional: fill port 18080 manually to observe PORT_CONFLICT (then free it).
12. **SPECTRA after-comparison:** rerun the before-snapshot commands; `diff` must show only the new `nimbusops-nginx-demo-*` entry; spectra-frontend/backend Status and StartedAt unchanged.
13. **Cleanup:** dashboard Stop (leave container Exited) or `docker stop` + `docker rm nimbusops-nginx-demo-*` (explicit name, NOT prune); stop agent process; delete `backend/nimbusops.db` to reset test state; optionally `rm -rf ~/projects/nimbusops ~/.nimbusops`. Networks/volumes/images untouched.

Safety constraints throughout: no `docker system prune`, no volume/image deletion, no daemon config changes, no firewall changes, no systemd services, no package installs, container names always `nimbusops-*`, SPECTRA containers never referenced by agent operations.

## 9. Rollback Strategy

| Artifact | Rollback |
|---|---|
| Managed container | `docker rm -f nimbusops-nginx-demo-*` (exact name; label-verified first) |
| Agent process | Ctrl+C / kill PID (user process, no service) |
| Agent files | `rm -rf ~/projects/nimbusops ~/.nimbusops` |
| Backend state | delete `backend/nimbusops.db` (Windows-local) |
| Backend/frontend | stop processes (Windows-local) |
| SPECTRA | No rollback needed — never touched; verified via before/after diff |
| Docker daemon/networks | No rollback needed — no config changes; test bridge (if created) removed by exact name |
| Port 18080 | Freed automatically when container removed |

## 10. Safety Verdict

**SAFE FOR APPROVAL** — execution appears feasible but still requires authorization.

Rationale (observed facts):
- Docker 29.9.2 healthy, david in docker group, 0 name collisions, 744 GB free disk.
- SPECTRA healthy and on port 8080 — port change to 18080 in code is the one mandatory pre-flight fix.
- Tailscale direct connectivity both directions; outbound-only agent protocol confirmed compatible.
- All 7 Phase 2 limitations classified ACCEPTABLE for an isolated test (one MUST-FIX-BEFORE-EXPOSURE port change handled pre-flight).

Key risks (accepted, mitigated):
1. Shared Docker daemon with 15 production containers — mitigated by agent allowlist + prefix + fixed argv + explicit-name-only cleanup.
2. 3.1 GiB free RAM on a loaded 2-core host — nginx-demo footprint is negligible; agent venv small.
3. Unauthenticated mutation endpoints — tailnet-private, documented trusted-local model.
4. Result truncation edge (>2048 chars) — not exercisable with nginx-demo payloads.

STOPPING HERE per the strict stop condition. Awaiting user approval before Stage B (any mutation on DavidLab, deployment, or Phase 3 work).
