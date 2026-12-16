# Architecture

Status: `v1.0.0-rc2`, overall verdict **NOT GO** — multi-host soak, Ubuntu
amd64 acceptance, and incident-closure evidence are still outstanding
(`docs/SOAK_AND_INCIDENT_CHECKLIST.md`). Test counts are verified per domain
by the coordinator at release time and are deliberately not claimed here.

```text
Browser dashboard (React SPA, same origin)
        |  /api/v1, HttpOnly cookie + CSRF (or Bearer)
        v
Control plane (FastAPI, single worker) ---- SQLite (WAL)
        ^                                        ^
        |  outbound HTTPS: enroll / heartbeat /  |  online backup API
        |  telemetry / command poll / result     |  (scripts/backup_sqlite.py)
Host agent (Python, per managed host)
        |  constrained Docker CLI (managed labels only)
        v
Docker Engine -> approved template containers (loopback 18080-18084)
```

## Components

- **Frontend** (`frontend/`): React 18 + TypeScript + Vite 7 +
  react-router 7, Vitest 4. Same-origin contract: it calls `/api/v1` on its
  own origin with `credentials: same-origin`; a reverse proxy serves the SPA
  and proxies the API under one origin. `npm audit` is clean at the time of
  the audit integration.
- **Backend** (`backend/`): FastAPI 0.133.1 / Starlette 1.3.1, SQLAlchemy,
  SQLite (WAL, foreign keys on, busy timeout). Single worker by design:
  rate limiters, the claim-timeout reconciler, and retention pruning are
  in-process. On boot: `create_all()` + additive idempotent migrations +
  approved-template seeding.
- **Agent** (`agent/`, version `1.0.0rc2`): psutil telemetry, heartbeat with
  managed-only Docker inventory, command polling with a durable journal,
  and a hardened executor (digest-pinned images, `--platform linux/amd64`,
  loopback-only publish, resource ceilings, label verification before any
  mutation, HTTP probe with degraded reporting). Plain HTTP to a
  non-loopback control plane is rejected without explicit opt-in.
- **Provisioning** (`backend/app/provisioning/`): SSH automatic setup with
  pinned host keys, SHA-256-verified agent bundle
  (`frontend/public/releases/nimbusops-agent-1.0.0rc2-debian1-linux-amd64.tar.gz`),
  bootstrap token via stdin/tmpfs, phased install evidence.

## Approved templates

Exactly five digest-pinned templates, each published on a loopback host port:

| Key | Name | Host port |
|---|---|---|
| `nginx-demo` | Nginx Web Server | 18080 |
| `traefik-whoami` | Traefik Whoami | 18081 |
| `caddy-web` | Caddy Web Server | 18082 |
| `apache-httpd` | Apache HTTP Server | 18083 |
| `http-echo` | HTTP Echo Service | 18084 |

## Key flows

1. **Enrollment**: operator issues a single-use bootstrap token for an exact
   hostname → agent enrolls (rate-limited endpoint) → identity persisted
   (0600) → heartbeat/telemetry loop. Legacy shared-token enrollment is
   opt-in only; `disabled` refuses all enrollment.
2. **Reads**: operator session cookie (HttpOnly + CSRF for mutations) or
   Bearer token; `require_read` gates every GET/HEAD except
   `/api/v1/health` and `/api/v1/ready`. Sessions idle-expire in 30 min.
3. **Deploy/lifecycle**: ADMIN creates an operation (deduplicated per
   deployment; one in-flight op enforced by a unique index) → agent claims
   it with a fencing generation → executor pulls the pinned
   `linux/amd64` image, runs with hardening, probes HTTP → result recorded
   (SUCCEEDED / FAILED / UNKNOWN; SUCCEEDED + `degraded=true` when the probe
   never saw 200). Stale results cannot overwrite terminal evidence.
4. **Inventory**: each heartbeat may carry a managed-only snapshot with
   `incomplete`/`truncated`/`managed_only`/`total_containers`; storage is
   bounded (managed first) and truncation is marked, never hidden.
5. **Backup/restore**: online backup API snapshots with integrity check +
   retention; restore removes stale `-wal`/`-shm` sidecars before swapping
   the file (`docs/BACKUP_RESTORE.md`).

## Deployment shapes

- **Docker/compose** (new): hardened backend image (multi-stage
  `python:3.13-slim`, non-root, read-only FS, healthcheck, no docker.sock)
  published on `127.0.0.1:8000` only, behind a TLS reverse proxy that also
  serves the built SPA. See `Dockerfile`, `docker-compose.yml`.
- **systemd examples** (`deploy/examples/`): inert parameterized units for
  API, web (Caddy), telemetry agent, and executor agent. Not yet validated
  with `systemd-analyze verify` on Linux — manual token/syntax audit only.
- **Local development**: `docs/DEVELOPMENT.md`.

## Honest status

Implemented and unit/integration-tested: auth, enrollment, telemetry,
inventory, lifecycle operations, provisioning, backup tooling, CI gates
(tests, build, dependency audit, p0 Python tests). Not yet evidenced:
≥60-minute multi-host soak, Ubuntu 24.04 amd64 host acceptance, systemd
unit validation on Linux, incident closure. The release verdict stays
NOT GO until those gates produce recorded evidence.
