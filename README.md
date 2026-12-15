# NimbusOps

A centralized, cloud-ready platform for monitoring Linux hosts and managing
approved Docker application deployments across private and public
infrastructure — one web dashboard instead of separate SSH sessions and
Docker commands per server.

NimbusOps is an academic Cloud Computing project at Sekolah Vokasi,
Universitas Gadjah Mada. Development is **product-first, local-first,
hybrid-ready**. It is not a cloud provider and not a replacement for
Docker Engine: the browser never talks to a host agent or to Docker
directly, and the agent only ever runs constrained, label-scoped Docker
operations for approved application templates.

![NimbusOps dashboard overview](docs/screenshots/docker-demo/01-overview.png)

## What it does

- **Host monitoring** — a Python agent on each managed Linux host reports
  heartbeat plus CPU/RAM/disk telemetry; the dashboard shows connectivity
  (online/stale/offline/revoked), history, and host events.
- **Approved Docker deployments** — deploy/start/stop/restart only
  catalog templates (for example the Nginx demo) on enrolled hosts, with
  durable operation records, genuine operation IDs, and honest
  unknown/failure outcomes. Docker interaction uses fixed argv
  invocations of the Docker CLI, scoped by `nimbusops.*` labels to
  NimbusOps-created resources.
- **Secure enrollment** — operators (ADMIN/VIEWER) sign in to the
  dashboard; mutations require an operator session. Hosts enroll with a
  single-use, hostname-scoped bootstrap token and then hold their own
  per-agent credential. See [Security](docs/SECURITY.md).
- **Add Server provisioning** — semi-automatic onboarding of an existing
  Ubuntu host from the dashboard: register target, read-only SSH
  preflight, operator confirms the plan, then an INSTALL job runs.
  Nothing is installed without that explicit confirmation. See
  [Self-service Add Server](docs/SELF_SERVICE_ADD_SERVER.md) and
  [Operator provisioning](docs/OPERATOR_PROVISIONING.md).

## Architecture

```text
Dashboard (React/Vite) --HTTP--> Control Server (FastAPI/SQLite) <--poll/result-- Host Agent (Python)
                                       |                                             |
                                       |                                        Docker CLI (constrained)
                                       |                                             v
                                     Browser                                   Managed containers
                                                                             (nimbusops-* labels)
```

The agent initiates all communication outbound (heartbeat, telemetry,
command polling, result submission); there is no inbound agent listener
and the Docker socket is never exposed over TCP. Command delivery is
exactly-once via an atomic QUEUED→RUNNING claim, and results are
first-write-wins. Details: [Architecture](docs/ARCHITECTURE.md),
[API contract](docs/API.md), [Data contract](docs/DATA_CONTRACT.md),
[Security model](docs/SECURITY.md),
[TLS trust contract](docs/TLS_TRUST_CONTRACT.md).

## Project status and branches

- **Default branch: `main`.** This README is on
  **`integration/full-mvp-rc`**, the full-MVP release-candidate
  integration branch. The two branches have diverged and this branch has
  **not** been merged into `main`; check the GitHub compare view for the
  current ahead/behind counts before basing work on either one.
- **Release candidate RC2 (`v1.0.0-rc2`)**, derived from `v1.0.0-rc1`,
  closes the audited RC1 security/correctness/reliability defects
  (F01–F15) with regression tests. The evidence-backed verdict, including
  what remained blocked on the development machine, is in
  [RC2 final verdict](docs/RC2_FINAL_VERDICT.md).
- Phase 1 (single-host monitoring) and Phase 2 (Docker deployment MVP)
  are implemented; later phases added multi-host management, secure
  enrollment (Phase 3B), provisioning, and the template catalog. What was
  executed vs. blocked at each step is recorded per phase in
  [docs/](docs/README.md) — acceptance reports there are historical
  evidence, not current-status claims.
- A real-Docker lifecycle (deploy/stop/start/failure against a live
  daemon, no mocks) is recorded in
  [Docker demo readiness](docs/DOCKER_DEMO_READINESS.md), with screenshots
  under [docs/screenshots/docker-demo/](docs/screenshots/docker-demo/).
- The supplied PRD v1.1 is dated 8 November 2026 and marked
  **DRAFT / REVIEW REQUIRED**; group and lecturer approval has not been
  independently established. See the [PRD digest](docs/PRD.md) and
  [Roadmap](docs/ROADMAP.md).

## Quick start (local)

Full setup, including the agent and Docker features:
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). Short version (Linux/macOS;
Windows equivalents are in the development guide):

```bash
# 1. Backend (control server) — from the repository root
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
cp backend/.env.example backend/.env   # set a long random enrollment token
cd backend && ../.venv/bin/python -m uvicorn app.main:app --port 8000
#    health: http://127.0.0.1:8000/api/v1/health   API docs: /api/docs

# 2. Frontend (dashboard) — second terminal
cd frontend && npm install && npm run dev   # http://localhost:5173

# 3. Agent (managed Linux host) — see docs/DEVELOPMENT.md section 3
#    and agent/README.md; it enrolls, then reports every 30 s.
```

Monitoring works without Docker; deployment operations on a host without
a working Docker Engine report `DOCKER_UNAVAILABLE` honestly instead of
failing silently.

### Tests

```bash
.venv/bin/python -m pytest   # backend + agent + integration (pytest.ini)
cd frontend && npm test      # Vitest unit tests
cd frontend && npm run build # TypeScript check + Vite production build
```

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml), see
[docs/CI.md](docs/CI.md)) runs the Python suite, Vitest, and the
production build on pull requests to `main` and pushes to `main`. It
needs no Docker Engine, SSH, or production secrets.

## Repository map

| Path | What is in it |
| --- | --- |
| [frontend/](frontend/README.md) | React 18 + Vite + Tailwind dashboard: `src/views/` (Overview, Servers, Applications, Activity, Settings, onboarding), `src/api/`, `src/hooks/`, `src/lib/`, `src/ui/`, `src/components/`; `public/` serves the onboarding prep script and pinned agent release bundles; `scripts/` holds browser/e2e checks |
| [backend/](backend/README.md) | FastAPI control server: `app/api/` routers, `app/core/` (config, DB, security), `app/services/`, `app/provisioning/` (SSH preflight/install worker), `app/models/`, `scripts/` operator utilities, `tests/` + `tests_integration/` |
| [agent/](agent/README.md) | Python host agent (`nimbusops_agent/`): telemetry, heartbeat, enrollment, constrained Docker execution, command worker; `tests/` |
| [scripts/](scripts/README.md) | Operator/demo automation outside the product: `onboarding/` helpers and `p0/` demo rehearsal + always-on harness (with its own tests) |
| [deploy/](deploy/README.md) | Agent release building (`build_agent_release.py`, `rebuild_agent_release.py`), installer, CA preparation, and inert deployment [examples](deploy/examples/README.md) |
| [docs/](docs/README.md) | All documentation, indexed: active guides, architecture/contracts, runbooks, demo evidence, plans/specs/ADRs, and the historical acceptance archive |
| `infra/` | Reserved for future infrastructure definitions (currently only `.gitkeep`) |
| [DESIGN.md](DESIGN.md) | Visual direction for the console ("Sky and Cloud") and UI fix list |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution and validation workflow |
| `pytest.ini` | Python test paths: `backend/tests`, `agent/tests`, `backend/tests_integration` |

## Documentation

Start at the [docs index](docs/README.md). The most useful entry points:

- Run it: [Development guide](docs/DEVELOPMENT.md) ·
  [Environment reference](docs/ENV_REFERENCE.md) ·
  [Troubleshooting](docs/TROUBLESHOOTING.md)
- Understand it: [Architecture](docs/ARCHITECTURE.md) ·
  [API](docs/API.md) · [Security](docs/SECURITY.md) ·
  [Data contract](docs/DATA_CONTRACT.md)
- Operate it: [Operator provisioning](docs/OPERATOR_PROVISIONING.md) ·
  [Self-service Add Server](docs/SELF_SERVICE_ADD_SERVER.md) ·
  [Backup & restore](docs/BACKUP_RESTORE.md) ·
  [Release runbook](docs/RELEASE_RUNBOOK.md)
- Evidence: [Docker demo readiness](docs/DOCKER_DEMO_READINESS.md) ·
  [RC2 final verdict](docs/RC2_FINAL_VERDICT.md) ·
  [Phase 1 verification](docs/PHASE1_VERIFICATION.md) ·
  [Phase 2 verification](docs/PHASE2_VERIFICATION.md)

## Contributing

Read the [PRD digest](docs/PRD.md), [architecture](docs/ARCHITECTURE.md),
and current phase acceptance criteria before making changes. Use focused
branches and conventional commits, preserve existing work, and submit
changes for group review. See [CONTRIBUTING.md](CONTRIBUTING.md).
