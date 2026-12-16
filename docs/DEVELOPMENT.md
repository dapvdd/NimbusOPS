# Development

## Prerequisites

- Python 3.13 (CI pins 3.13.7), Node 24 (engines: `^20.19.0 || >=22.12.0`),
  Docker only for real deployment/lifecycle validation.

## Backend + agent

```bash
python -m venv .venv
.venv/bin/pip install -c backend/constraints.txt -r backend/requirements.txt -r agent/requirements.txt

# Required in the default bootstrap enrollment mode (never commit real values):
export NIMBUSOPS_TOKEN_PEPPER="$(openssl rand -hex 32)"
export NIMBUSOPS_ENROLLMENT_MODE=bootstrap
export NIMBUSOPS_SESSION_COOKIE_SECURE=false   # loopback HTTP preview only
export NIMBUSOPS_BROWSER_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
export NIMBUSOPS_CORS_ORIGINS=http://localhost:5173

.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Dependencies: direct pins in `backend/requirements.txt` (fastapi 0.133.1,
starlette 1.3.1, …), full resolved set in `backend/constraints.txt`.
After any dependency change (including Dependabot PRs), regenerate the
constraints from a clean install and re-run the audit job locally:
`pip-audit -r backend/requirements.txt -r agent/requirements.txt`.

There is no default operator. Create the first ADMIN directly in the DB:

```python
from backend.app.core.db import session_scope
from backend.app.core.security import hash_operator_password
from backend.app.models import Operator
with session_scope() as db:
    db.add(Operator(username="admin",
                    password_hash=hash_operator_password("<pw>"), role="ADMIN"))
```

## Frontend

```bash
cd frontend
npm ci
npm run dev     # Vite dev server; same-origin /api/v1 contract in production
npm test        # Vitest 4
npm run build   # tsc -b && vite build
npm audit --audit-level=high
```

Stack: React 18, react-router 7, Vite 7, TypeScript, Tailwind 3.

## Agent (local smoke)

```bash
# Issue a bootstrap token in the UI first; pass it via file/env, never argv.
printf '%s' '<bootstrap token>' > /tmp/bootstrap.token && chmod 600 /tmp/bootstrap.token
.venv/bin/python -m nimbusops_agent --server-url http://127.0.0.1:8000 \
  --bootstrap-token-file /tmp/bootstrap.token --telemetry-only
```

Plain HTTP is accepted only for loopback servers. For a non-loopback dev
server use HTTPS, or explicitly opt in with
`NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP=true` (credentials exposed; dev only).
Agent version is `1.0.0rc2` (`agent/nimbusops_agent/__init__.py`); after
changing agent source, rebuild the release bundle (below) or
`test_tls_release.py` fails — by design.

## Agent release bundle

```bash
.venv/bin/python -m deploy.rebuild_agent_release \
  frontend/public/releases/nimbusops-agent-1.0.0rc2-debian1-linux-amd64.tar.gz \
  frontend/public/releases/nimbusops-agent-1.0.0rc2-debian1-linux-amd64.tar.gz
```

The script reuses the previous bundle's pinned wheels and prints the new
SHA-256. Update `AGENT_RELEASE`/`AGENT_SHA256` in
`backend/app/provisioning/ssh.py` **and** `frontend/src/lib/agentCommands.ts`
to the same values, verify `backend/tests/test_tls_release.py`, and only
then delete the superseded tarball.

## Docker (backend)

```bash
cp deploy/examples/backend.env.example .env   # substitute tokens, chmod 600
docker compose up -d --build                  # API on 127.0.0.1:8000 only
curl http://127.0.0.1:8000/api/v1/health
```

The image is multi-stage `python:3.13-slim`, non-root, read-only FS, no
Docker socket. Serve the built SPA + API under one origin with a TLS
reverse proxy (see `deploy/examples/Caddyfile.example`).

## Tests & CI

```bash
.venv/bin/python -m pytest -q                          # backend + agent + integration
.venv/bin/python -m pytest -q scripts/p0/always_on/tests
cd frontend && npm test && npx tsc -b && npx vite build
```

CI (`.github/workflows/ci.yml`, read-only permissions, SHA-pinned actions):
Python tests, backend-only install/import guard, frontend tests, frontend
build, dependency audit (pip-audit + `npm audit --audit-level=high`), and
the p0 always-on Python tests. The p0 shell tests need root on a disposable
Linux host and the `.ps1` tests need Windows, so they stay manual runbook
steps. Dependabot watches pip (backend + agent), npm (frontend), and
GitHub Actions weekly.

## Backup / restore

```bash
.venv/bin/python scripts/backup_sqlite.py backup \
  --db backend/nimbusops.db --out-dir backups --keep 14
# restore (server stopped):
.venv/bin/python scripts/backup_sqlite.py restore \
  --snapshot backups/nimbusops-<stamp>.db --db backend/nimbusops.db
```

See `docs/BACKUP_RESTORE.md`.
