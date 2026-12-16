# NIMBUSOPS × DAVIDLAB — DEPLOYMENT READINESS

> **Addendum (audit integration, 2026-12-15): prerequisite status update.**
> The audit below is the original 2026-11-16 read-only assessment; DavidLab
> itself was not touched. Code-side prerequisites that changed since:
>
> - **Read authentication (was P0 #1):** operational reads are gated by
>   `require_read` (operator session/Bearer); only `/api/v1/health` and
>   `/api/v1/ready` are anonymous. Enrollment defaults to bootstrap with a
>   mandatory token pepper and rate limiting; login is rate limited per
>   (username, IP); API docs are off by default.
> - **Inventory leakage (was P0 #2):** agent inventory is now managed-only
>   (label-filtered by Docker and re-checked per row) with
>   `incomplete`/`truncated`/`managed_only`/`total_containers` honesty
>   flags, so unmanaged homelab containers are not reported. Running the
>   DavidLab agent `--telemetry-only` remains the conservative choice
>   until the owner decides otherwise.
> - **Containerization (was P0 #4 / PREREQ-3 / OPS-01):** a hardened
>   multi-stage `Dockerfile` (python:3.13-slim, non-root, read-only FS,
>   healthcheck, no Docker socket) and `docker-compose.yml`
>   (127.0.0.1-only publish, resource limits, persistent volume,
>   cap_drop ALL, no-new-privileges, log rotation) now exist and were
>   build/run/health validated in Colima (arm64) — **not** on DavidLab or
>   Ubuntu amd64; that acceptance is still open
>   (`docs/SOAK_AND_INCIDENT_CHECKLIST.md`).
> - **Same-origin cookie/CSRF (was P0 #3):** unchanged by design — the SPA
>   and API must share one origin (reverse proxy), or SameSite=Strict
>   cookies will not flow. Plan the DavidLab routing accordingly.
> - Overall release verdict remains **NOT GO** (soak, Ubuntu amd64,
>   incident closure). Deployment still requires explicit owner approval
>   and the remaining prerequisites below.

---

## Original audit (2026-11-16, read-only)

**Document Identifier:** `NIMBUSOPS-AUDIT-DAVIDLAB-2026-11-16`  
**Date:** Monday, November 16, 2026  
**Auditor:** Senior DevOps Engineer, Infrastructure Architect & Security Reviewer  
**Audit Target:** Host `david-lab` (SSH: `ssh david-lab`) & NimbusOps Application Repository  
**Execution Mode:** STRICT READ-ONLY AUDIT (Zero mutations, zero package installs, zero service modifications)  
**Final Verdict:** **CONDITIONAL GO** (Strict architectural and cryptographic prerequisites must be met prior to deployment)

---

## 1. Executive Summary & Verdict

### Final Verdict: CONDITIONAL GO
DavidLab possesses sufficient disk capacity (740 GiB free), available memory (2.8 GiB available), modern container tooling (Docker Engine 29.9.2, Docker Compose v5.6.1), and an existing Cloudflare Tunnel binary (`cloudflared 2026.10.4`) to safely host an isolated NimbusOps FastAPI backend and SQLite database.

However, deployment is **STRICTLY BLOCKED (HOLD)** until five blocking (P0) prerequisites are satisfied:
1. **Unmerged Authentication Branch:** The current `main` branch (`adf459e`) exposes read endpoints (`/api/v1/hosts`, `/api/v1/applications`) without authentication. The `feature/classroom-auth` branch must be finalized, thoroughly tested, and merged.
2. **Homelab Information Leakage via Agent Inventory:** If the NimbusOps monitoring agent runs on DavidLab without `--telemetry-only`, its `inventory()` engine inspects the host Docker socket and transmits metadata for all 19 private homelab containers (`spectra`, `davidcloud`, `trading-bot`) to the classroom-visible NimbusOps dashboard.
3. **Cross-Origin Cookie & CSRF Architecture:** Deploying the React frontend on Cloudflare Pages (`https://<project>.pages.dev`) while serving the API over a separate Cloudflare Tunnel domain (`https://api.<domain>`) causes modern browsers to drop or block `SameSite=Strict` session cookies unless the Cloudflare Pages proxy/redirect architecture or same-site cookie routing is explicitly established.
4. **Missing Containerization Assets:** The repository contains no production `Dockerfile` or `docker-compose.yml` for the FastAPI backend.
5. **Preservation of Windows Demo Runtime:** The running Windows demo backend (`127.0.0.1:8020` / `100.70.17.124:8020`) and frontend (`127.0.0.1:5173`) must remain completely isolated and untouched.

---

## 2. Phase 1 — DavidLab Host Audit (Observed Evidence)

All observations were gathered live via non-destructive read-only commands executed through `ssh david-lab`.

### 2.1 Host Hardware & Operating System

| Parameter | Observed Value | Operational Implications |
|---|---|---|
| **Hostname** | `david-lab` | Target bare-metal host |
| **OS Distribution** | Debian GNU/Linux 13 (trixie) x86_64 | Modern glibc and system libraries |
| **Kernel** | `6.12.113+deb13-amd64` | Native container cgroup v2 support |
| **CPU Model** | Intel(R) Core(TM) i3 CPU M 350 @ 2.27GHz | 1st Gen Arrandale/Westmere architecture (circa 2010) |
| **CPU Topo** | 1 Socket / 2 Cores / 4 Threads | Limited processing capacity; baseline load already elevated |
| **Instruction Sets** | MMX, SSE, SSE2, SSE3, SSSE3, SSE4.1, SSE4.2 | **NO AVX / NO AVX2**. Any binary or container wheel requiring AVX will trigger `SIGILL`. Python slim images run cleanly. |
| **RAM (Total / Used / Avail)** | 7.6 GiB total / 4.7 GiB used / **2.8 GiB available** | Adequate buffer for a lightweight (~100-200 MiB) FastAPI container |
| **Swap (Total / Used / Free)** | 3.8 GiB total / 1.4 GiB used / 2.4 GiB free | Swap is active; container memory must be capped to prevent thrashing |
| **Root Disk (`/dev/sda5`)** | 905 GiB total / 119 GiB used / **740 GiB free** (14% utilized) | Generous disk capacity for SQLite database and logs |
| **System Uptime & Load** | Uptime 22 days; Load average: `2.57, 1.72, 1.53` | CPU load is already high (~50-65% across 2 physical cores) |

### 2.2 Docker & Container Runtime

| Component | Version | Verification / Status |
|---|---|---|
| **Docker Engine** | `29.9.2, build a82e528` | Functional, socket at `/var/run/docker.sock` |
| **Docker Compose** | `v5.6.1` | Native Compose v2 CLI plugin |
| **Active Containers** | 19 running containers | 0 stopped, 0 unhealthy |

#### Running Container Inventory & Resource Footprint

| Container Name | Image / Role | Published Ports / Bindings | CPU % | Mem Usage / Limit | Mem % | Health |
|---|---|---|---|---|---|---|
| `spectra-m25-frontend` | Nginx (SPECTRA) | `100.113.157.0:8096->8080/tcp` | 0.00% | 6.3 MiB / 7.56 GiB | 0.08% | Active |
| `spectra-m25-backend` | FastAPI (SPECTRA) | Internal `8000/tcp` | 0.25% | 84.3 MiB / 7.56 GiB | 1.09% | Healthy |
| `nimbusops-nginx-demo-a058c4eb` | `nginx:1.27-alpine` | `0.0.0.0:18080->80/tcp`, `[::]:18080` | 0.00% | 5.5 MiB / 7.56 GiB | 0.07% | Active |
| `spectra-m2-staging-backend-1` | Python (SPECTRA) | Internal `8000/tcp` | 0.26% | 95.4 MiB / 7.56 GiB | 1.23% | Healthy |
| `spectra-m2-staging-frontend-1` | Nginx (SPECTRA) | `100.113.157.0:8095->8080/tcp` | 0.00% | 3.3 MiB / 7.56 GiB | 0.04% | Active |
| `spectra-frontend` | Nginx (SPECTRA Prod) | `100.113.157.0:8080->8080/tcp` | 0.00% | 4.3 MiB / 7.56 GiB | 0.06% | Active |
| `spectra-backend` | Python (SPECTRA Prod) | Internal `8000/tcp` | 0.25% | 109.2 MiB / 7.56 GiB | 1.41% | Healthy |
| `nas-grafana` | Grafana | `127.0.0.1:3000`, `100.113.157.0:13000` | 1.37% | 367.1 MiB / 7.56 GiB | 4.74% | Active |
| `nas-prometheus` | Prometheus | `127.0.0.1:9090`, `100.113.157.0:19090` | 0.57% | 72.3 MiB / 7.56 GiB | 0.93% | Active |
| `homelab-homepage` | Node.js Dashboard | `100.113.157.0:3002->3000/tcp` | 0.01% | 85.9 MiB / 7.56 GiB | 1.11% | Healthy |
| `nexus-opencode-telegram` | Python Bot | Internal | 0.04% | 88.3 MiB / 7.56 GiB | 1.14% | Healthy |
| `mammon-dashboard` | Python App | `100.113.157.0:8765->8000/tcp` | 0.19% | 55.7 MiB / 384 MiB | 14.49% | Healthy |
| `davidcloud-app` | Nextcloud / PHP | `127.0.0.1:8081->80/tcp` | 0.01% | 79.6 MiB / 1.25 GiB | 6.22% | Active |
| `davidcloud-cron` | Nextcloud Cron | Internal | 0.00% | 59.8 MiB / 256 MiB | 23.36% | Active |
| `davidcloud-db` | MariaDB | Internal `3306/tcp` | 0.01% | 44.1 MiB / 640 MiB | 6.88% | Healthy |
| `davidcloud-redis` | Redis Cache | Internal `6379/tcp` | 1.78% | 8.3 MiB / 160 MiB | 5.21% | Healthy |
| `opencode-telegram-bot` | Python Bot | Internal | 0.34% | 85.6 MiB / 7.56 GiB | 1.11% | Healthy |
| `nas-blackbox-exporter` | Exporter | Internal `9115/tcp` | 0.56% | 21.4 MiB / 7.56 GiB | 0.28% | Active |
| `nas-node-exporter` | Node Exporter | Internal `9100/tcp` | 0.00% | 19.9 MiB / 7.56 GiB | 0.26% | Active |
| `netdata` | Netdata Agent | `100.113.157.0:19999->19999/tcp` | 2.42% | 176.2 MiB / 384 MiB | 45.89% | Healthy |

*Observation on `nimbusops-nginx-demo-a058c4eb`:* An Nginx demo container launched during earlier Stage B verification is currently running on `0.0.0.0:18080`. This container is managed under label `nimbusops.managed=true`.

### 2.3 Network Architecture & Port Allocation

#### Existing Listening Ports
- **Public / Wildcard (`0.0.0.0` / `[::]`):**
  - Port `22` (OpenSSH)
  - Ports `139`, `445` (Samba daemon)
  - Port `18080` (`nimbusops-nginx-demo-a058c4eb`)
- **Tailscale Interface (`100.113.157.0`):**
  - Ports `443`, `8443`, `9443` (Managed by `tailscale serve`, proxying to loopback ports `49152`, `4096`, and `8081`)
  - Port `3002` (`homelab-homepage`)
  - Port `8080` (`spectra-frontend` production — **CRITICAL RESERVED PORT**)
  - Port `8095` (`spectra-m2-staging-frontend-1`)
  - Port `8096` (`spectra-m25-frontend`)
  - Port `8765` (`mammon-dashboard`)
  - Port `13000` (`nas-grafana`)
  - Port `18790` (`python3` service)
  - Port `19090` (`nas-prometheus`)
  - Port `19999` (`netdata`)
- **Loopback (`127.0.0.1`):**
  - Port `631` (CUPS)
  - Port `3000` (Grafana internal)
  - Port `3100` (Node log collector)
  - Ports `4097`, `4098`, `4099`, `4101` (OpenCode runtime)
  - Port `8081` (`davidcloud-app`)
  - Port `8642` (Internal utility)
  - Port `8766` (Python internal)
  - Port `9090` (Prometheus internal)
  - Port `49152` (Python / DCC backend)

#### Port Conflict Analysis
- Standard HTTP port `8080` is strictly reserved by SPECTRA production.
- Standard backend port `8000` is used inside internal bridge networks by SPECTRA backends. While not currently bound on the host root namespace, using `8000` on the host risks conflict and confusion.
- **Recommended Free Port for NimbusOps Backend:** Bind exclusively to `127.0.0.1:18000` (Loopback only).

### 2.4 Reverse Proxy & Cloudflare Tunnel Status
- **Host Reverse Proxy:** DavidLab runs no public Nginx/Caddy on `0.0.0.0:80/443`. Inbound access is strictly segmented via Tailscale.
- **Cloudflare Tunnel (`cloudflared`):**
  - Binary installed at `/usr/local/bin/cloudflared` (`version 2026.10.4`).
  - No active tunnel service, configuration directory (`/etc/cloudflared`), or systemd unit currently exists.
  - Deployment of an HTTPS endpoint requires establishing a Cloudflare Tunnel connector connecting outbound to Cloudflare's edge.

### 2.5 Storage Conventions & Isolation
- All projects follow the convention: `/home/david/projects/<project-name>`.
- The root partition (`/`) resides on a 905 GB volume with **740 GB free space**.
- Storage for NimbusOps deployment must reside in a dedicated directory:
  `/home/david/projects/nimbusops-deploy/` with a sub-directory `./data/` for SQLite persistence (permissions `0700`, owner `1000:1000`).

### 2.6 Active Systemd Supervisors & Watchdogs
- `davidlab-control-center.service` (DCC): Running under user `david`.
- `guard.service`: DavidLab Guard (alert and auto-recovery daemon). Inspection of `/etc/systemd/system/guard.service` verifies that Guard is restricted to an allowlist of specific containers (`config/guard.json`) via fixed argv. It will not interfere with unlisted NimbusOps containers.
- Existing background NimbusOps processes: Two agent processes (`PID 1550007` and `PID 1559540`) are currently active in `/home/david/projects/nimbusops/NimbusOPS/agent`, attempting to reach the demo Windows server at `http://100.70.17.124:8020` (failing due to Windows firewall/offline state).

---

## 3. Phase 2 — NimbusOps Application Audit (Observed Evidence)

Inspection of local repositories (`C:\Users\user\Development\NimbusOPS` and worktrees).

### 3.1 FastAPI Backend Runtime
- **Framework & ASGI:** FastAPI 0.115.14 running on Uvicorn standard 0.34.0.
- **Python Compatibility:** Python 3.11, 3.12, 3.13 tested.
- **Resource Footprint:** ~85-115 MiB resident memory (RSS).
- **Core Dependencies:** `sqlalchemy==2.0.43`, `pydantic==2.11.9`, `pydantic-settings==2.10.1`, `python-multipart==0.0.20`.

### 3.2 SQLite Persistence & Migration Dynamics
- **Database Engine:** SQLite accessed via SQLAlchemy 2.0.
- **Path Resolution:** `app/core/db.py` resolves relative paths against `backend/` or absolute paths via `NIMBUSOPS_DATABASE_URL`.
- **Concurrency & Pragmas:**
  - `PRAGMA foreign_keys = ON`
  - `PRAGMA busy_timeout = 5000` (5-second lock queue)
  - `PRAGMA journal_mode = WAL` (Write-Ahead Logging creates `.db-wal` and `.db-shm` files)
- **Lifecycle Migrations:**
  - `app/main.py` executes `create_all()` and `upgrade_phase3b()` idempotently during the FastAPI `lifespan` startup.
  - Tables automatically managed: `hosts`, `telemetry`, `deployments`, `operations`, `bootstrap_tokens`, `operators`, `operator_sessions`, `host_events`, `inventory_snapshots`.
  - Concurrency Notice: SQLite in WAL mode permits concurrent readers with a single writer. For a single backend instance mounted to local storage, it is safe and stable.

### 3.3 Required Environment Variables (Names Only)
The application reads configuration with prefix `NIMBUSOPS_`:

| Environment Variable Name | Purpose | Production Default / Recommendation |
|---|---|---|
| `NIMBUSOPS_DATABASE_URL` | SQLite path | `sqlite:////app/data/nimbusops.db` |
| `NIMBUSOPS_ENROLLMENT_TOKEN` | Shared secret for agent bootstrap | Required string (non-empty; empty returns 503) |
| `NIMBUSOPS_TOKEN_PEPPER` | Pepper for agent token hashing | Cryptographically random string |
| `NIMBUSOPS_CORS_ORIGINS` | Browser origins permitted by CORS | Exact Cloudflare Pages domain (no `*`) |
| `NIMBUSOPS_BROWSER_ORIGINS` | Permitted origins for CSRF checks | Exact Cloudflare Pages domain |
| `NIMBUSOPS_SESSION_COOKIE_SECURE` | HTTPS flag for session cookies | `True` (enforced for Cloudflare Pages / Tunnel) |
| `NIMBUSOPS_OPERATOR_SESSION_TTL_SECONDS`| Operator cookie/session lifetime | `43200` (12 hours) |
| `NIMBUSOPS_LOGIN_RATE_LIMIT_ATTEMPTS` | Sliding window login attempts | `5` |
| `NIMBUSOPS_LOGIN_RATE_LIMIT_WINDOW_SECONDS`| Sliding window duration | `300` |
| `NIMBUSOPS_STALE_THRESHOLD_SECONDS` | Heartbeat stale boundary | `90` |
| `NIMBUSOPS_OFFLINE_THRESHOLD_SECONDS` | Heartbeat offline boundary | `600` |
| `NIMBUSOPS_TELEMETRY_RETENTION_ROWS` | Metrics rows retained per host | `1440` |

*Security Rule:* Values must be loaded exclusively via `.env` file with file permissions `0600` (`chmod 600 .env`), owned by `david:david`.

### 3.4 Container Readiness & Packaging Gaps
- **Missing Dockerfile:** Neither `main` nor `feature/classroom-auth` contains a Dockerfile for the backend or frontend.
- **Readiness Status:** Not containerized. A multi-stage, unprivileged Dockerfile based on `python:3.12-slim` must be created.

### 3.5 Health & Readiness Endpoints
- **Liveness/Health:** `GET /api/v1/health`
  - Returns `{"status": "ok", "service": "nimbusops-control-server", "version": "...", "database": "ok" | "degraded"}`.
  - Queries `SELECT 1` on the SQLite database.
  - Remains unauthenticated in all branches (safe for Cloudflare Tunnel health checks and Docker healthchecks).

### 3.6 Database Backup & Recovery Specification
- **Backup Mechanism:** Because WAL mode keeps recent transactions in `nimbusops.db-wal`, a standard file copy (`cp`) can yield a corrupted or incomplete snapshot.
- **Safe Hot Backup:** Must invoke the SQLite online backup API:
  ```bash
  sqlite3 /app/data/nimbusops.db ".backup '/app/data/backups/nimbusops-backup-$(date +%Y%m%d%H%M%S).db'"
  ```
- **Recovery Procedure:** Stop container -> restore `.db` file -> delete residual `-wal` and `-shm` files -> verify permissions (`0600`) -> start container.

### 3.7 Frontend & Cloudflare Pages Integration
- In `frontend/src/api/client.ts`, `const API_BASE = "/api/v1";` is currently hardcoded as a relative path.
- In Vite development, `/api` is proxied via `vite.config.ts`.
- When deployed on Cloudflare Pages, the frontend bundle is served statically. Without adjustments, relative fetches to `/api/v1` will fail (Cloudflare Pages 404).
- **Architectural Requirement:** Either:
  1. Frontend code must support an environmental base URL: `const API_BASE = (import.meta.env.VITE_API_BASE_URL || "") + "/api/v1";`, OR
  2. Cloudflare Pages routing rule (`_redirects` or `_routes.json`) must proxy `/api/*` to the Cloudflare Tunnel URL so that browser requests remain same-origin.

### 3.8 Cookie, CORS, CSRF, and HTTPS Requirements
- **Cookie Authentication in `feature/classroom-auth`:**
  - Cookies: `nimbusops_session` (session token) and `nimbusops_csrf` (CSRF seed).
  - Attributes: `HttpOnly=True`, `Secure=True`, `SameSite=Strict`, `Path=/api/v1`.
- **Cross-Origin Pitfall:** If Cloudflare Pages is at `https://nimbusops.pages.dev` and the API Tunnel is at `https://api.nimbusops.<custom-domain>.com`:
  - `SameSite=Strict` cookies will NOT be transmitted cross-site!
  - `fetch()` requires `credentials: "include"`.
  - Backend `CORSMiddleware` in `main.py` currently specifies `allow_credentials=False`. This must be updated to `allow_credentials=True` when cookie sessions are enabled.
  - **Best Practice Solution:** Configure Cloudflare Pages `_redirects` proxying:
    ```text
    /api/* https://api.nimbusops.<custom-domain>.com/api/:splat 200
    ```
    This eliminates cross-origin complexity, permits `SameSite=Strict`, and simplifies CORS.

### 3.9 Agent-to-Backend Connectivity
- Agents connect strictly outbound via HTTP/HTTPS POST.
- The DavidLab agent connects to `http://127.0.0.1:18000` (or `http://100.113.157.0:18000`).
- Remote agents (e.g., student laptops or cloud VMs) connect via the public Cloudflare Tunnel URL (`https://api.nimbusops.<custom-domain>.com`).
- Payloads: Heartbeat and telemetry cycles execute every 10–60 seconds, generating negligible network overhead (<5 KB per cycle).

### 3.10 Compatibility with Admin/Viewer Authentication Branch
- In `feature/classroom-auth`, operational reads (`/api/v1/hosts`, `/api/v1/applications`) are protected by `require_read`.
- Role-based separation gates all mutative operations (`deploy`, `start`, `stop`, `revoke`, `issue-token`) behind `ADMIN`, while allowing students/evaluators read-only inspection with role `VIEWER`.
- **Verdict on Branch State:** The branch is currently in development in a local worktree. It is NOT ready for production deployment until task checklist items 3, 4, and 5 in its plan are completed and verified GREEN.

---

## 4. Phase 3 — Proposed Target Architecture

```text
       [ University Students / Evaluators ]
                         │
        ┌────────────────┴────────────────┐
        │                                 │
        ▼ (HTTPS)                         ▼ (HTTPS)
┌───────────────────────┐       ┌───────────────────────────────┐
│   Cloudflare Pages    │       │       Cloudflare Tunnel       │
│  (React/Vite Frontend)│       │    (Encrypted Edge Ingress)   │
└───────────┬───────────┘       └───────────────┬───────────────┘
            │                                   │
            │ (Proxy /api/*)                    │ (Outbound TLS tunnel)
            └───────────────────────────────────┤
                                                │
════════════════════════════════════════════════╪═══════════════════════════════════
                                                │ (DavidLab Ingress)
                                                ▼
                                    ┌───────────────────────┐
                                    │    cloudflared CLI    │
                                    │  (/usr/local/bin)     │
                                    └───────────┬───────────┘
                                                │
                                                ▼ (HTTP Loopback: 127.0.0.1:18000)
                        ┌───────────────────────────────────────────────┐
                        │        Docker Container: nimbusops-backend    │
                        │                                               │
                        │  • FastAPI / Uvicorn (non-root UID 1000)      │
                        │  • Read-only rootfs + tmpfs /tmp              │
                        │  • cpus: 0.50, mem_limit: 256M                │
                        │  • NO Docker socket mounted (/var/run/docker) │
                        └───────────────────────┬───────────────────────┘
                                                │
                                                ▼ (Internal Volume Mount)
                                    ┌───────────────────────┐
                                    │ Isolated SQLite Vol   │
                                    │ /app/data/nimbusops.db│
                                    │ (WAL Mode + 0600)     │
                                    └───────────────────────┘

═══════════════════════════════════════════════════════════════════════════════════
 DavidLab Host Telemetry (Optional)
   ┌────────────────────────────────────────┐
   │ NimbusOps Agent (Python native venv)  │
   │ Flag: --telemetry-only                 │ ──(HTTP POST)──► 127.0.0.1:18000
   │ • CPU / Memory / Disk metrics only     │
   │ • NO Docker socket access              │
   │ • NO command polling / execution       │
   └────────────────────────────────────────┘
```

### 4.1 Strict Isolation & Security Architecture
1. **Ingress Boundary:**
   - Zero inbound ports opened on DavidLab firewall or home router.
   - Outbound-only tunnel established via `cloudflared`.
   - Ingress terminates at container port `127.0.0.1:18000`.
2. **Container Privilege Boundary:**
   - Container executes as non-root user `appuser` (UID `1000`, GID `1000`).
   - `security_opt: [no-new-privileges:true]`.
   - `read_only: true` (root filesystem immutable).
   - `tmpfs: [/tmp:size=64M,mode=1777]`.
   - **Docker Socket Mount Prohibited:** `/var/run/docker.sock` is NOT mounted into the backend container under any circumstances.
3. **Storage Boundary:**
   - Host path `/home/david/projects/nimbusops-deploy/data` mounted to `/app/data`.
   - Directory mode `0700`, files `0600`, owned by UID `1000:1000`.
4. **Resource Constraints:**
   - Memory Limit: `256m` (with `mem_reservation: 128m`).
   - CPU Quota: `cpus: "0.50"` (at most 50% of one core).
   - Restart Policy: `unless-stopped`.
5. **Host Monitoring Agent Policy:**
   - If DavidLab is enrolled as a monitored host, the agent MUST execute with `--telemetry-only`.
   - It must run under an unprivileged user without membership in the `docker` group.

---

## 5. Phase 4 — Security & Demo Readiness Assessment

### 5.1 Cloudflare Tunnel Public Exposure Evaluation
- **Assessment:** Exposing the NimbusOps backend via Cloudflare Tunnel is acceptable **only after** operational reads are authenticated. Exposing the current `main` branch would make the entire host inventory and telemetry publicly visible to any internet scanner.
- **WAF & Rate Limiting:** Cloudflare edge rules should be configured to apply rate limits on `/api/v1/operators/session/login` (max 10 requests/minute per IP) to prevent distributed brute-force attacks against operator credentials.

### 5.2 RBAC & Classroom Viewer Isolation
- **Role Enforcement:**
  - `ADMIN`: Full access (create bootstrap tokens, enroll hosts, deploy containers, start/stop services, revoke credentials).
  - `VIEWER`: Strictly read-only access (view hosts, inspect telemetry graphs, view deployment status, read audit logs).
- **Exploitation Mitigation:** Even if a classroom student manipulates browser DevTools to craft direct `POST /api/v1/applications/deploy` requests, the backend API dependency `require_operator("ADMIN")` rejects the request with HTTP 403 `OPERATOR_FORBIDDEN`.

### 5.3 Sensitive Host Information Exposure Assessment
- **Critical Vulnerability Identified:** The default agent implementation runs `DockerExecutor().inventory()`, querying Docker for all running containers on the host.
- **Blast Radius:** If the agent runs on DavidLab without restriction, the classroom UI displays:
  - Container names: `spectra-frontend`, `spectra-backend`, `davidcloud-app`, `davidcloud-db`, `trading-paper-5m-hybrid`.
  - Internal IP addresses, image tags, and uptime.
- **Mandatory Control:** DavidLab host monitoring must run strictly with `--telemetry-only`. This flag bypasses `DockerExecutor`, completely preventing container inspection.

### 5.4 Comparison: DavidLab vs Dedicated Demo Host

| Dimension | Hosting on DavidLab (Proposed) | Dedicated Demo Host (e.g. Windows Laptop / Cloud VM) |
|---|---|---|
| **Homelab Isolation** | Requires strict `--telemetry-only` and port isolation | Physical isolation; zero risk to homelab services |
| **Availability** | High (24/7 server running 22+ days uptime) | Subject to laptop sleep, Wi-Fi changes, battery |
| **Performance Overhead**| Adds load to a 2010 Core i3 already at load 1.5–2.5 | Offloads load entirely from DavidLab |
| **Ingress Setup** | Clean via `cloudflared` | Requires ngrok, Cloudflare Tunnel on Windows, or local-only demo |
| **Auditor Recommendation**| **Host the Backend on DavidLab** (Docker, 256MB limit). **Monitor DavidLab only in telemetry-only mode.** Keep Windows laptop as an enrolled worker/demo target. |

---

## 6. Risk Assessment Matrix (P0 / P1 / P2)

| Risk ID | Severity | Category | Risk Description | Concrete Mitigation |
|---|---|---|---|---|
| **SEC-01** | **P0** | Security | Current `main` exposes all read endpoints (`/hosts`, `/applications`) without authentication over public Tunnel. | **BLOCK DEPLOYMENT** until `feature/classroom-auth` is completed, reviewed, and merged to `main`. |
| **SEC-02** | **P0** | Privacy / Security | Agent without `--telemetry-only` scans DavidLab Docker socket, leaking SPECTRA and trading container metadata to students. | Force `--telemetry-only` in DavidLab agent launcher; run agent as unprivileged user without `docker` group membership. |
| **SEC-03** | **P0** | Architecture | Cross-origin cookie blockage between Cloudflare Pages and Tunnel API prevents viewer login. | Configure Cloudflare Pages `_redirects` proxying `/api/*` to the Tunnel, enforcing true same-origin cookies. |
| **OPS-01** | **P1** | Packaging | No backend Dockerfile or docker-compose.yml exists in the repository. | Build and test a standardized, unprivileged `Dockerfile` and `docker-compose.yml` prior to release. |
| **OPS-02** | **P1** | Performance | Dual-core CPU (Core i3 M 350) has load 1.5–2.5; runaway backend could degrade SPECTRA trading containers. | Enforce `cpus: "0.50"` and `mem_limit: 256m` in `docker-compose.yml`. |
| **DAT-01** | **P1** | Reliability | SQLite WAL corruption during cold file copy backup. | Use SQLite online backup API (`sqlite3 .backup`) via scheduled cron backup script. |
| **NET-01** | **P2** | Networking | Potential port collision if backend binds to `0.0.0.0:8000` or `100.113.157.0:8080`. | Bind backend strictly to loopback `127.0.0.1:18000`. |
| **APP-01** | **P2** | Frontend | Hardcoded `API_BASE = "/api/v1"` in client breaks if proxying is not configured. | Use Cloudflare Pages `/api/*` redirect proxy or configure environment-based base URL. |

---

## 7. Exact Prerequisites Before Deployment Checklist

Before any deployment on DavidLab is authorized, the following items must be verified:

- [ ] **PREREQ-1 (Auth Merge):** `feature/classroom-auth` branch must pass all unit and integration tests (backend and frontend), with all tasks marked complete, and be cleanly merged into `main`.
- [ ] **PREREQ-2 (Cookie & Proxy Verification):** Cloudflare Pages must be configured with `_redirects` proxying `/api/*` to the Cloudflare Tunnel hostname to maintain a single origin for cookies.
- [ ] **PREREQ-3 (Dockerfile & Compose Packaging):** A hardened `Dockerfile` (multi-stage, non-root, Python 3.12-slim) and `docker-compose.yml` must be authored and verified in a local test environment.
- [ ] **PREREQ-4 (Telemetry-Only Flag Validation):** DavidLab agent must be explicitly configured with `--telemetry-only` and verified to ensure `info["inventory"]` is omitted from heartbeats.
- [ ] **PREREQ-5 (Loopback Binding):** Backend service must be verified to listen solely on `127.0.0.1:18000` (zero exposure on `0.0.0.0` or Tailscale).
- [ ] **PREREQ-6 (Secret Generation):** Strong cryptographic random secrets generated for `NIMBUSOPS_ENROLLMENT_TOKEN` and `NIMBUSOPS_TOKEN_PEPPER` (min 32 bytes hex), stored in `deploy/.env` with permissions `0600`.
- [ ] **PREREQ-7 (Windows Demo Isolation):** Windows demo runtime processes (port 8020, port 5173) must remain completely independent and unmodified.

---

## 8. Safe Deployment and Rollback Plan (Documentation Only)

*NOTICE: This plan is for documentation and review purposes only. No commands will be executed until explicit user authorization is provided.*

### 8.1 Deployment Layout on DavidLab

```text
/home/david/projects/nimbusops-deploy/
├── docker-compose.yml       (Permissions: 0644, owned by david:david)
├── .env                     (Permissions: 0600, owned by david:david)
├── data/                    (Permissions: 0700, owned by 1000:1000)
│   ├── nimbusops.db
│   ├── nimbusops.db-wal
│   └── nimbusops.db-shm
├── backups/                 (Permissions: 0700, owned by david:david)
└── scripts/
    └── backup.sh            (Permissions: 0755, owned by david:david)
```

### 8.2 Production Docker Compose Specification (`docker-compose.yml`)

```yaml
services:
  nimbusops-backend:
    build:
      context: ./src
      dockerfile: Dockerfile
    image: nimbusops-backend:1.0.0
    container_name: nimbusops-control-server
    restart: unless-stopped
    user: "1000:1000"
    read_only: true
    security_opt:
      - no-new-privileges:true
    cap_drop:
      - ALL
    ports:
      - "127.0.0.1:18000:8000"
    environment:
      - NIMBUSOPS_DATABASE_URL=sqlite:////app/data/nimbusops.db
      - NIMBUSOPS_CORS_ORIGINS=https://nimbusops.pages.dev
      - NIMBUSOPS_BROWSER_ORIGINS=https://nimbusops.pages.dev
      - NIMBUSOPS_SESSION_COOKIE_SECURE=true
    env_file:
      - .env
    volumes:
      - ./data:/app/data:rw
    tmpfs:
      - /tmp:size=64M,mode=1777
    deploy:
      resources:
        limits:
          cpus: "0.50"
          memory: 256M
        reservations:
          memory: 128M
    healthcheck:
      test: ["CMD", "python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 10s
    logging:
      driver: "json-file"
      options:
        max-size: "10m"
        max-file: "3"
```

### 8.3 Cloudflare Tunnel Configuration (`/etc/cloudflared/config.yml`)

```yaml
tunnel: <TUNNEL_UUID>
credentials-file: /etc/cloudflared/<TUNNEL_UUID>.json

ingress:
  - hostname: api.nimbusops.<custom-domain>.com
    service: http://127.0.0.1:18000
    originRequest:
      connectTimeout: 10s
      noTLSVerify: false
  - service: http_status:404
```

### 8.4 Automated Hot Backup Procedure (`scripts/backup.sh`)

```bash
#!/bin/bash
set -euo pipefail
BACKUP_DIR="/home/david/projects/nimbusops-deploy/backups"
DB_PATH="/home/david/projects/nimbusops-deploy/data/nimbusops.db"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
TARGET="${BACKUP_DIR}/nimbusops_${TIMESTAMP}.db"

mkdir -p "${BACKUP_DIR}"
# Safe online SQLite backup
sqlite3 "${DB_PATH}" ".backup '${TARGET}'"
chmod 0600 "${TARGET}"

# Retain rolling 14 days of backups
find "${BACKUP_DIR}" -name "nimbusops_*.db" -mtime +14 -delete
```

### 8.5 Safe Rollback Plan
If any anomaly, resource pressure, or functional regression is detected post-deployment:
1. **Stop NimbusOps Container:**
   ```bash
   cd /home/david/projects/nimbusops-deploy && docker compose down
   ```
2. **Stop Cloudflare Ingress:**
   ```bash
   sudo systemctl stop cloudflared
   ```
3. **Verify Homelab Integrity:**
   - Execute `docker ps` to ensure all 19 homelab containers (`spectra-*`, `davidcloud-*`, etc.) remain in `Up (healthy)` state.
   - Verify SPECTRA production endpoint: `curl -s http://100.113.157.0:8080/`
4. **Database Rollback (if necessary):**
   ```bash
   cd /home/david/projects/nimbusops-deploy
   cp backups/nimbusops_pre_deployment.db data/nimbusops.db
   rm -f data/nimbusops.db-wal data/nimbusops.db-shm
   chmod 0600 data/nimbusops.db
   ```
5. **Zero Residue Guarantee:** Because the deployment is strictly contained within `/home/david/projects/nimbusops-deploy` and binds only to `127.0.0.1:18000`, stopping the compose stack immediately and completely restores DavidLab to its pre-audit state with zero host residue.

---

## 9. Final Verdict & Sign-Off

| Assessment Dimension | Rating | Auditor Findings |
|---|---|---|
| **Host Resource Feasibility** | **PASS** | 740 GB disk, 2.8 GB RAM headroom; 256 MB container limit is safe |
| **Port & Network Isolation** | **PASS** | 127.0.0.1:18000 loopback binding prevents all host and Tailscale conflicts |
| **Existing Homelab Safety** | **PASS** | Zero interference with SPECTRA, Nextcloud, Guard, or NAS services |
| **Ingress Architecture** | **PASS** | Cloudflare Tunnel allows zero inbound ports; no port forwarding needed |
| **Application Security on `main`** | **FAIL (BLOCKED)** | Reads unauthenticated on `main`; must merge `feature/classroom-auth` |
| **Host Privacy & Inventory** | **CONDITIONAL** | Agent must be restricted to `--telemetry-only` to avoid homelab leaks |
| **Container Packaging** | **PENDING** | Dockerfile and Compose assets must be created and verified |

### Overall Verdict: CONDITIONAL GO
DavidLab is technically capable and safe to host the NimbusOps FastAPI backend and SQLite database. Deployment may proceed **only after** the 7 prerequisites in Section 7 are formally satisfied and explicit user approval is granted.

---
*Audit completed under strict read-only execution boundaries. No live services were mutated.*
