# NimbusOps

NimbusOps is a self-hosted operations console for monitoring Linux hosts and managing operator-approved Docker applications across private and public infrastructure.

The dashboard brings host health, telemetry, application lifecycle actions, and operation evidence into one place. The control plane does not provision cloud infrastructure or replace Docker Engine.

![NimbusOps dashboard overview](docs/screenshots/docker-demo/01-overview.png)

## Project status

**Release candidate: `v1.0.0-rc2` — not release-ready.** The current [RC2 final verdict](docs/RC2_FINAL_VERDICT.md) is **NOT GO**. The audit-integration pass hardened enrollment/auth defaults, read authentication, agent HTTP policy, inventory/degraded honesty signals, dependencies (fastapi 0.133.1 / starlette 1.3.1, react-router 7 / vite 7 / vitest 4), and added a hardened backend `Dockerfile`/`docker-compose.yml`, backup tooling, Dependabot + dependency-audit CI, and the pinned agent bundle for Ubuntu 24.04, Debian 12 and Debian 13 amd64 — but the multi-host soak (≥60 min), Ubuntu 24.04 amd64 acceptance, systemd validation, and incident-closure gates remain open ([checklist](docs/SOAK_AND_INCIDENT_CHECKLIST.md)).

Features for monitoring, deployment operations, operator authentication, and secure host enrollment are implemented across Phases 1–3B. Their implementation status should not be read as production or release certification. See the [verification records](docs/README.md#verification-and-release) for evidence and outstanding gates.

## What it does

- Collects CPU, memory, disk, heartbeat, and host identity data from enrolled Linux agents.
- Shows host connectivity states, including online, stale, offline, and revoked.
- Provides operator sessions with ADMIN and VIEWER roles.
- Uses single-use bootstrap tokens for secure host enrollment and re-enrollment.
- Deploys five approved, digest-pinned application templates (loopback ports 18080–18084) and tracks operation IDs, results, errors, degraded (probe-unverified) successes, and unknown outcomes.
- Reports managed-only Docker inventory with explicit completeness flags (`incomplete`/`truncated`/`managed_only`/`total_containers`).
- Keeps lifecycle operations constrained to NimbusOps-managed Docker resources.

## Architecture

```text
Browser dashboard (React) <-> Control plane (FastAPI) <-> SQLite
                                      ^
                                      | authenticated outbound requests
                                      |
                              Host agent (Python)
                                      |
                              Docker CLI -> Engine
```

The host agent initiates authenticated requests to the control plane for enrollment, heartbeat, telemetry, and command polling. The browser does not connect directly to the agent or Docker Engine. Docker operations use constrained CLI invocations and are scoped to NimbusOps-managed resources. See [Architecture](docs/ARCHITECTURE.md) and the [Security model](docs/SECURITY.md).

## Technology

| Component | Implementation |
| --- | --- |
| Dashboard | React, TypeScript, Vite, Tailwind CSS |
| Control plane | Python, FastAPI, SQLAlchemy, SQLite |
| Host agent | Python, psutil, authenticated HTTP |
| Application runtime | Docker Engine, through the constrained host agent |

## Get started

Use the [local development guide](docs/DEVELOPMENT.md) for prerequisites, environment configuration, and setup instructions for the control plane, dashboard, and host agent. For deployment, see the hardened `Dockerfile`/`docker-compose.yml` (API on loopback behind a TLS reverse proxy), [backup/restore](docs/BACKUP_RESTORE.md), and the [environment reference](docs/ENV_REFERENCE.md).

Docker Engine is required to validate real deployment and lifecycle behavior. It is not a substitute for the isolated-host and multi-host acceptance gates documented in the release records.

## Quality checks

The GitHub Actions workflow runs backend and agent tests, a backend-only install guard, frontend tests, a frontend type-check/build, a dependency audit (pip-audit + `npm audit --audit-level=high`), and the p0 always-on Python tests on pull requests and pushes to `main`. Dependabot watches pip, npm, and GitHub Actions weekly.

```bash
# From the repository root
python -m pytest -q

# Frontend tests and production build
cd frontend
npm ci
npm test
npm run build
```

See [CI documentation](docs/CI.md) for workflow details. Test results do not imply that the blocked live acceptance gates have passed.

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

The [console redesign prototypes](docs/design/nimbusops-console-ui-redesign/) are static HTML references. Their sample data and interactions are illustrative; they are not connected to the live API.

## Contributing

Read the [PRD digest](docs/PRD.md), [architecture](docs/ARCHITECTURE.md),
and current phase acceptance criteria before making changes. Use focused
branches and conventional commits, preserve existing work, and submit
changes for group review. See [CONTRIBUTING.md](CONTRIBUTING.md).
