# Development

This guide runs the full local stack from a source checkout: the FastAPI
control plane (backend) on port 8000, the React dashboard (frontend) on
port 5173, and one host agent reporting telemetry for the machine you are
developing on. It covers Windows (CMD) and Linux/macOS side by side; the
Windows path is the one verified on a real laptop (Python 3.12.5,
Node 24, clone at `D:\dev\NimbusOPS`), and the Linux/macOS commands are the
same steps with POSIX paths.

Docker is **not** required for local monitoring development: backend,
frontend, and a telemetry-only agent all run directly on the host. Docker
Engine is only needed to validate real deployment/lifecycle behavior (the
approved application templates use loopback ports 18080–18084 on the
managed host), and the supported deployment target for managed hosts is
Linux (Ubuntu 24.04 / Debian 12 / Debian 13 amd64 for the pinned agent
bundle). A Windows machine can run the control plane, dashboard, and a
telemetry-only agent for development; it is not a supported Docker
executor target.

## Prerequisites

- **Python 3.11+** (verified locally with 3.12.5; CI pins 3.13.7, and the
  agent package itself declares `>=3.10`).
- **Node** satisfying the frontend engines field (`^20.19.0 || >=22.12.0`;
  verified locally with Node 24; `frontend/.nvmrc` currently says 26).
- **Git**.
- **Docker**: optional, only for deployment/lifecycle validation and the
  containerized backend described at the end of this guide.

Check what you have:

```bat
python --version
node --version
git --version
```

```bash
python3 --version
node --version
git --version
```

## 1. Configure the backend (`backend/.env`)

Copy the example environment file and edit the copy. Never commit the real
`.env` (it is gitignored); the example contains placeholders only.

Windows CMD (from the repository root):

```bat
cd /d D:\dev\NimbusOPS
copy backend\.env.example backend\.env
notepad backend\.env
```

Linux/macOS:

```bash
cd ~/dev/NimbusOPS   # wherever you cloned the repository
cp backend/.env.example backend/.env
$EDITOR backend/.env
```

In `backend/.env`, at minimum:

1. **Replace the `NIMBUSOPS_TOKEN_PEPPER` placeholder with a random value
   of at least 32 characters.** This is mandatory in the default bootstrap
   enrollment mode — the backend refuses to start without a pepper of
   ≥32 characters, and the shipped placeholder is public knowledge, so
   leaving it in place would defeat the hashing it keys. Generate one:

   ```bat
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

   ```bash
   python3 -c "import secrets; print(secrets.token_hex(32))"
   # or, where OpenSSL is available:
   openssl rand -hex 32
   ```

   Paste the output as the value, e.g.
   `NIMBUSOPS_TOKEN_PEPPER=<64 hex characters>`. Set it **once, before any
   agent enrolls or any operator session exists, and keep it stable**:
   the pepper is mixed into the stored hashes of agent, session, and
   bootstrap tokens (and the CSRF key), so changing it later invalidates
   all of those hashes — enrolled agents and logged-in sessions stop
   authenticating.

2. **Enrollment mode stays `bootstrap`** (the default):
   `NIMBUSOPS_ENROLLMENT_MODE=bootstrap` means only single-use,
   hostname-scoped bootstrap tokens issued from the dashboard can enroll
   an agent. The legacy shared-token path is an explicit opt-in only
   (`NIMBUSOPS_ENROLLMENT_MODE=legacy` plus an entropy-checked
   `NIMBUSOPS_ENROLLMENT_TOKEN` of ≥32 random characters); do not enable
   it for normal development. `disabled` turns enrollment off entirely.

3. **For plain-HTTP localhost development only**, uncomment/set:

   ```ini
   NIMBUSOPS_SESSION_COOKIE_SECURE=false
   ```

   The session cookie defaults to `Secure`, which browsers silently drop
   over `http://localhost:5173`, making login appear to succeed and then
   immediately bounce back to the login page. Keep it `true` (the default)
   anywhere the dashboard is served over HTTPS.

The remaining defaults in the example (SQLite database at
`backend/nimbusops.db`, CORS/browser origins for `http://localhost:5173`,
bootstrap token TTL of 600 seconds, thresholds) are fine for local
development. See [`docs/ENV_REFERENCE.md`](ENV_REFERENCE.md) for the full
list of variables the code actually reads.

> **Working-directory note:** the backend loads `.env` relative to the
> process working directory, so `backend/.env` is only picked up when the
> backend is started **from the `backend/` folder** (as in step 3 below).
> Starting uvicorn from the repository root without exported variables
> means no pepper is found and startup fails in bootstrap mode.

## 2. Install Python dependencies

Create one virtualenv at the repository root and install both the backend
and agent requirements into it:

Windows CMD:

```bat
cd /d D:\dev\NimbusOPS
python -m venv .venv
.venv\Scripts\python -m pip install -c backend\constraints.txt -r backend\requirements.txt -r agent\requirements.txt
```

Linux/macOS:

```bash
cd ~/dev/NimbusOPS
python3 -m venv .venv
.venv/bin/python -m pip install -c backend/constraints.txt -r backend/requirements.txt -r agent/requirements.txt
```

Dependencies: direct pins in `backend/requirements.txt` (fastapi 0.133.1,
starlette 1.3.1, …), full resolved set in `backend/constraints.txt`.
After any dependency change (including Dependabot PRs), regenerate the
constraints from a clean install and re-run the audit job locally:
`pip-audit -r backend/requirements.txt -r agent/requirements.txt`.

## 3. Start the backend (terminal 1)

Run uvicorn from the `backend/` folder so `backend/.env` is loaded:

Windows CMD:

```bat
cd /d D:\dev\NimbusOPS\backend
..\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Linux/macOS:

```bash
cd ~/dev/NimbusOPS/backend
../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On first start the backend creates the SQLite database
(`backend/nimbusops.db`) and its tables. Verify it is up — the health
endpoint is anonymous:

- <http://127.0.0.1:8000/api/v1/health> in a browser, or
  `curl http://127.0.0.1:8000/api/v1/health`.

Leave this terminal running. Stop the backend later with `Ctrl+C`.

## 4. Create the first admin operator

There is no default operator and no sign-up endpoint. After the backend
has run at least once (so the database tables exist), create the first
ADMIN from a second terminal. The script prompts for the password with
hidden input; it must be at least 12 characters. Creating a username that
already exists is rejected.

Windows CMD:

```bat
cd /d D:\dev\NimbusOPS\backend
set PYTHONPATH=..
..\.venv\Scripts\python -m backend.scripts.create_operator --username admin
```

Linux/macOS:

```bash
cd ~/dev/NimbusOPS/backend
PYTHONPATH=.. ../.venv/bin/python -m backend.scripts.create_operator --username admin
```

Running from `backend/` makes the script read the same `backend/.env` as
the server (same database URL and pepper); `PYTHONPATH=..` makes the
`backend.scripts` package importable from there.

## 5. Start the frontend (terminal 2)

Windows CMD:

```bat
cd /d D:\dev\NimbusOPS\frontend
npm ci
npm run dev
```

Linux/macOS:

```bash
cd ~/dev/NimbusOPS/frontend
npm ci
npm run dev
```

Open <http://localhost:5173> and log in with the admin account from step 4.
The Vite dev server proxies `/api` to the backend at
`http://127.0.0.1:8000`, so the backend from step 3 must be running; if it
is not, the dashboard loads but every API call fails (see
Troubleshooting).

Stack: React 18, react-router 7, Vite 7, TypeScript, Tailwind 3.
Other frontend commands: `npm test` (Vitest 4), `npm run build`
(`tsc -b && vite build`), `npm audit --audit-level=high`.

At this point the dashboard works but the fleet is empty — no agent has
enrolled yet.

## 6. Enroll and run the agent (terminal 3)

Enrollment uses a single-use bootstrap token issued from the dashboard;
there is no shared enrollment token to copy into config in the default
mode.

1. In the dashboard, go to **Add Server → Manual Bootstrap**.
2. Enter the **exact hostname** of the machine the agent will run on (the
   token is bound to it). On Windows, `hostname` in CMD prints it — for
   example `zims`. On Linux/macOS, `hostname` does the same.
3. Choose **Telemetry only** for monitoring development (CPU/memory/disk/
   heartbeat, no Docker inventory or command execution). The Docker
   executor mode is for Linux hosts with Docker; enabling Docker for a
   host is a separate, explicit operator action on the host page.
4. Generate the token and copy it immediately — it is shown once, is
   single-use, and expires after a short TTL (600 seconds by default).
   If it expires or you lose it, revoke/let it expire and issue a new one.
5. Start the agent right away, passing the token through the environment
   (never as a command-line argument — process arguments are readable by
   other users). In CMD, `set VAR=value` must have **no spaces around the
   `=`**; a trailing space becomes part of the value.

Windows CMD (first enrollment):

```bat
cd /d D:\dev\NimbusOPS\agent
set NIMBUSOPS_AGENT_SERVER_URL=http://127.0.0.1:8000
set NIMBUSOPS_AGENT_BOOTSTRAP_TOKEN=<paste the token from the dashboard>
set NIMBUSOPS_AGENT_INTERVAL=10
..\.venv\Scripts\python -m nimbusops_agent.main --telemetry-only
```

Linux/macOS (first enrollment):

```bash
cd ~/dev/NimbusOPS/agent
export NIMBUSOPS_AGENT_SERVER_URL=http://127.0.0.1:8000
export NIMBUSOPS_AGENT_BOOTSTRAP_TOKEN='<paste the token from the dashboard>'
export NIMBUSOPS_AGENT_INTERVAL=10
../.venv/bin/python -m nimbusops_agent.main --telemetry-only
```

Notes:

- `NIMBUSOPS_AGENT_INTERVAL=10` reports every 10 seconds, which makes the
  dashboard feel live while developing (the default is 30; allowed range
  5–3600).
- If the dashboard hostname differs from the machine's system hostname,
  also set `NIMBUSOPS_AGENT_HOSTNAME=<exact hostname from step 2>`; the
  token only enrolls the hostname it was issued for.
- On Linux/macOS you can avoid putting the token in the shell environment
  by writing it to a protected file and using
  `--bootstrap-token-file <path>` instead of the env var (create the file
  with mode `600`). Exactly one enrollment credential may be supplied.
- Plain HTTP is accepted only for loopback servers (`127.0.0.1`,
  `localhost`, `::1`). For a non-loopback dev server use HTTPS, or
  explicitly opt in with `NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP=true`
  (credentials exposed on the network; dev only).
- On successful enrollment the agent saves its identity (host id + agent
  token) to `~/.nimbusops/agent.json` — on Windows,
  `C:\Users\<you>\.nimbusops\agent.json`. **Later runs need no bootstrap
  token**: unset it (`set NIMBUSOPS_AGENT_BOOTSTRAP_TOKEN=` in CMD,
  `unset NIMBUSOPS_AGENT_BOOTSTRAP_TOKEN` in bash) and start the agent
  with just the server URL, interval, and `--telemetry-only` flag. Keep
  passing `--telemetry-only` on every run; the mode is a startup flag,
  not part of the saved identity.
- The host should appear in the dashboard as ONLINE with fresh telemetry
  within one interval. Agent version is `1.0.0rc2`
  (`agent/nimbusops_agent/__init__.py`); after changing agent source,
  rebuild the release bundle (below) or `test_tls_release.py` fails — by
  design.

For onboarding an existing Linux server through the dashboard's automatic
SSH setup instead of running the agent by hand, see
[`docs/SELF_SERVICE_ADD_SERVER.md`](SELF_SERVICE_ADD_SERVER.md).

## Restarting and stopping the stack

Start order: **backend → frontend → agent** (the agent needs the backend
to enroll/report; the frontend proxy needs the backend for API calls).
On a restart after the first enrollment, the agent needs no token:

Windows CMD (three terminals):

```bat
rem Terminal 1 — backend
cd /d D:\dev\NimbusOPS\backend
..\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

rem Terminal 2 — frontend
cd /d D:\dev\NimbusOPS\frontend
npm run dev

rem Terminal 3 — agent (identity already saved, no bootstrap token)
cd /d D:\dev\NimbusOPS\agent
set NIMBUSOPS_AGENT_SERVER_URL=http://127.0.0.1:8000
set NIMBUSOPS_AGENT_INTERVAL=10
..\.venv\Scripts\python -m nimbusops_agent.main --telemetry-only
```

Linux/macOS is identical with `../.venv/bin/python` and `export` instead
of `set`.

Stop each process with `Ctrl+C` in its terminal. For the npm/Vite
terminal on Windows, CMD asks `Terminate batch job (Y/N)?` — answer `Y`.

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Backend exits at startup complaining `NIMBUSOPS_TOKEN_PEPPER is required (>=32 chars)` | `backend/.env` missing, pepper shorter than 32 characters, or uvicorn started from the repo root so `backend/.env` was not loaded | Create `backend/.env` (step 1), set a generated pepper, and start uvicorn from the `backend/` folder |
| `ERROR: [Errno 10048] error while attempting to bind on address ('127.0.0.1', 8000)` (Windows; `address already in use` on Linux) | Another backend (or something else) already owns port 8000 — commonly an earlier backend terminal still running | Find it: `netstat -ano \| findstr :8000` (Windows) or `ss -ltnp \| grep :8000` (Linux). Stop that process (`Ctrl+C` in its terminal, or `taskkill /PID <pid> /F` on Windows), then start the backend again. Do not just pick a different port unless you also update the Vite proxy target (`API_PROXY_TARGET`) and the agent server URL |
| Vite console shows `ECONNREFUSED` proxy errors for `/api/...` | Backend is not running (or crashed) — the frontend itself is fine | Start/restart the backend (step 3) and check <http://127.0.0.1:8000/api/v1/health> |
| Login seems to succeed but bounces straight back to the login page | Session cookie has the `Secure` flag over plain HTTP, so the browser drops it | Set `NIMBUSOPS_SESSION_COOKIE_SECURE=false` in `backend/.env` (localhost HTTP only), restart the backend, log in again |
| `npm ci` fails with `EPERM` mentioning `esbuild` / files in use (Windows) | A previous Vite/esbuild process still holds files in `node_modules` | Stop the frontend (`Ctrl+C`, answer `Y`), then `taskkill /IM esbuild.exe /F`, delete the folder with `rmdir /s /q node_modules`, and run `npm ci` again |
| Agent enrollment fails with 401 | Bootstrap token expired (600 s default), already consumed, copied with extra whitespace (check for spaces around `=` in CMD `set`), or issued for a different hostname than the agent reports | Issue a fresh token via **Add Server → Manual Bootstrap** for the exact hostname and enroll immediately; set `NIMBUSOPS_AGENT_HOSTNAME` if the system hostname differs |
| Agent enrollment fails with 503 `ENROLLMENT_DISABLED` | Server enrollment mode is `disabled`, or a legacy shared token was presented while the server is not in legacy mode (or vice versa) | Keep `NIMBUSOPS_ENROLLMENT_MODE=bootstrap` in `backend/.env`, restart the backend, and enroll with a dashboard-issued bootstrap token. Legacy mode is an explicit opt-in, not the default |
| Dashboard loads and login works, but the fleet is empty / host never comes ONLINE | Agent is not running, enrolled against a different backend/database, or reporting to the wrong server URL | Start the agent (step 6) with `NIMBUSOPS_AGENT_SERVER_URL=http://127.0.0.1:8000` and watch its terminal for enrollment/heartbeat logs; confirm the hostname matches the token |
| Host shows STALE/OFFLINE | No heartbeat within the thresholds (90 s / 600 s defaults) — agent stopped or cannot reach the backend | Restart the agent (no token needed once enrolled); it reconnects on its own when the backend is reachable again |
| Agent exits with `credentials rejected, stopping` (exit 3) | Host was revoked, credentials rotated, or the database was reset/replaced while the agent kept its old identity | Re-enroll through the dashboard (revoked hosts need the operator re-enroll flow), or reset local state as below |

More operational symptoms are covered in
[`docs/TROUBLESHOOTING.md`](TROUBLESHOOTING.md).

## Resetting local state (start over)

To wipe a local development setup and enroll from scratch, delete the
backend database **and** the agent identity **together**, with all three
processes stopped:

Windows CMD:

```bat
cd /d D:\dev\NimbusOPS
del backend\nimbusops.db backend\nimbusops.db-wal backend\nimbusops.db-shm
del "%USERPROFILE%\.nimbusops\agent.json"
```

Linux/macOS:

```bash
cd ~/dev/NimbusOPS
rm -f backend/nimbusops.db backend/nimbusops.db-wal backend/nimbusops.db-shm
rm -f ~/.nimbusops/agent.json
```

(Adjust the paths if you overrode `NIMBUSOPS_DATABASE_URL` or
`NIMBUSOPS_AGENT_STATE_FILE`. The `-wal`/`-shm` files may not exist;
that is fine.)

Warning: this permanently deletes all local operators, hosts, telemetry,
and history. Deleting only one side leaves the other pointing at an
identity that no longer exists (an agent whose host the new database has
never seen, or a host record whose agent lost its credentials) and
enrollment will fail until you reset the other side too. Keep
`backend/.env` — in particular the pepper — unless you intend to
regenerate it as part of the reset; after a reset, start the backend,
recreate the admin (step 4), and enroll the agent with a fresh bootstrap
token (step 6).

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
steps. Dependabot watches pip (backend + agent) and npm (frontend)
weekly, and GitHub Actions monthly, opening one grouped minor/patch
pull request per ecosystem/directory; major version updates are
deferred to planned manual migrations (see [CI.md](CI.md)).

## Backup / restore

```bash
.venv/bin/python scripts/backup_sqlite.py backup \
  --db backend/nimbusops.db --out-dir backups --keep 14
# restore (server stopped):
.venv/bin/python scripts/backup_sqlite.py restore \
  --snapshot backups/nimbusops-<stamp>.db --db backend/nimbusops.db
```

See [`docs/BACKUP_RESTORE.md`](BACKUP_RESTORE.md).
