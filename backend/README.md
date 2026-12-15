# NimbusOps backend (control server)

FastAPI + SQLAlchemy + SQLite control plane: host registry and telemetry,
operator authentication, secure agent enrollment, approved Docker
deployment operations, and semi-automatic Add Server provisioning
(SSH preflight → operator confirmation → INSTALL job). The browser and
the agents both talk to this server; it never forwards credentials and
never exposes Docker.

## Run

From the repository root (Linux/macOS; Windows equivalents in
[../docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md)):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
cp backend/.env.example backend/.env   # placeholders only; set real values locally
cd backend && ../.venv/bin/python -m uvicorn app.main:app --port 8000
```

- Health: `http://127.0.0.1:8000/api/v1/health`
- Interactive API docs: `http://127.0.0.1:8000/api/docs`
  (contract: [../docs/API.md](../docs/API.md))
- The SQLite database is created automatically on first start.
- Configuration: `backend/.env.example` and
  [../docs/ENV_REFERENCE.md](../docs/ENV_REFERENCE.md). Never commit a
  real `.env`.

## Layout

| Path | Contents |
| --- | --- |
| `app/main.py` | FastAPI application entry point |
| `app/api/` | Routers: hosts/applications (browser), agents (credentialed), operators, bootstrap tokens, provisioning, host lifecycle, public |
| `app/core/` | Config, database/migrations, security (hashing, sessions), typed errors, codes |
| `app/services/` | Enrollment, hosts, deployments, host lifecycle, provisioning and cancellation logic |
| `app/provisioning/` | SSH transport, trust/CA handling, target registration, install worker/runner |
| `app/models/`, `app/schemas/` | SQLAlchemy models and request/response schemas |
| `scripts/` | Operator utilities: create operator / classroom viewer, auth-preview helpers |
| `tests/` | Unit/API test suite (pytest) |
| `tests_integration/` | Real-HTTP integration tests against a local uvicorn (Docker executor mocked; no Docker Engine required) |

## Tests

From the repository root: `.venv/bin/python -m pytest`
(paths configured in `../pytest.ini`, which also covers `agent/tests`).
Security model and known limits: [../docs/SECURITY.md](../docs/SECURITY.md).
