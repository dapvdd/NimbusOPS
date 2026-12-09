# NimbusOps

NimbusOps is a self-hosted operations console for monitoring Linux hosts and managing operator-approved Docker applications across private and public infrastructure.

The dashboard brings host health, telemetry, application lifecycle actions, and operation evidence into one place. The control plane does not provision cloud infrastructure or replace Docker Engine.

## Project status

**Release candidate: `v1.0.0-rc2` — not release-ready.** The current [RC2 final verdict](docs/RC2_FINAL_VERDICT.md) is **NOT GO**. The implementation and automated checks do not replace the remaining real-Docker runtime acceptance, multi-host soak, and incident-closure evidence.

Features for monitoring, deployment operations, operator authentication, and secure host enrollment are implemented across Phases 1–3B. Their implementation status should not be read as production or release certification. See the [verification records](docs/README.md#verification-and-release) for evidence and outstanding gates.

## What it does

- Collects CPU, memory, disk, heartbeat, and host identity data from enrolled Linux agents.
- Shows host connectivity states, including online, stale, offline, and revoked.
- Provides operator sessions with ADMIN and VIEWER roles.
- Uses single-use bootstrap tokens for secure host enrollment and re-enrollment.
- Deploys approved application templates and tracks operation IDs, results, errors, and unknown outcomes.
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

Use the [local development guide](docs/DEVELOPMENT.md) for prerequisites, environment configuration, and setup instructions for the control plane, dashboard, and host agent.

Docker Engine is required to validate real deployment and lifecycle behavior. It is not a substitute for the isolated-host and multi-host acceptance gates documented in the release records.

## Quality checks

The GitHub Actions workflow runs backend and agent tests, frontend tests, and a frontend type-check/build on pull requests and pushes to `main`.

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

## Repository layout

| Path | Purpose |
| --- | --- |
| `agent/` | Linux host agent and its tests |
| `backend/` | FastAPI control plane and its tests |
| `frontend/` | React dashboard and frontend tests |
| `docs/` | Product, architecture, operating, and verification documentation |
| `deploy/` | Deployment-related assets |
| `scripts/` | Development, verification, and operator scripts |

The [console redesign prototypes](docs/design/nimbusops-console-ui-redesign/) are static HTML references. Their sample data and interactions are illustrative; they are not connected to the live API.

## Documentation

Start with the [documentation index](docs/README.md), [contribution guide](CONTRIBUTING.md), and [design direction](DESIGN.md).
