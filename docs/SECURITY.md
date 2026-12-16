# Security model

Status: `v1.0.0-rc2`, overall release verdict **NOT GO** (multi-host soak,
Ubuntu amd64 acceptance, and incident closure gates are still open — see
`docs/SOAK_AND_INCIDENT_CHECKLIST.md`). This document describes the code as
it behaves today; it is not a production certification.

## Trust boundaries

- **Browser ↔ control plane**: same-origin only. The SPA calls `/api/v1` on
  its own origin with `credentials: same-origin`; serving the UI from a
  different origin than the API breaks cookie auth by design. Put a TLS
  reverse proxy in front (see `deploy/examples/Caddyfile.example`) and keep
  the API itself on loopback.
- **Agent ↔ control plane**: agents initiate outbound authenticated HTTPS
  requests (enroll, heartbeat, telemetry, command poll, result). The browser
  never talks to agents or Docker. Plain HTTP is accepted by the agent only
  for loopback servers; non-loopback HTTP is rejected unless the operator
  explicitly opts in with `NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP=true`
  (development/private-tunnel only, loud warning). A CA bundle
  (`--ca-bundle`) requires HTTPS.
- **Control plane ↔ Docker**: none. The API has no Docker socket access;
  the host agent runs constrained Docker CLI invocations on its own host,
  scoped to `nimbusops.managed` / `nimbusops.deployment` labelled resources,
  digest-pinned approved images, explicit `linux/amd64` platform,
  loopback-only published ports (templates on 18080–18084), and resource
  ceilings. Docker operations additionally require the operator to enable
  `docker_enabled` per host (default off).

## Operator authentication

- Passwords are hashed with **Argon2id** (`argon2-cffi` defaults); unknown
  usernames verify against a dummy hash so login is not a user oracle.
- Browser sessions use an **HttpOnly, SameSite=Strict** cookie
  (`nimbusops_session`, path `/api/v1`, `Secure` unless explicitly disabled
  for loopback preview) plus a CSRF token: cookie-authenticated mutations
  must present `X-CSRF-Token` (HMAC keyed by the token pepper) and an
  allowed `Origin` (`NIMBUSOPS_BROWSER_ORIGINS`). Bearer-token API clients
  are exempt from CSRF (no ambient cookie authority).
- Sessions expire absolutely after 12 h and idle-expire after **30 minutes**
  by default. Roles: `ADMIN` (mutations) and `VIEWER` (reads).
- **Read endpoints require authentication** (`require_read`): every GET/HEAD
  under the public/applications routers needs a valid session or Bearer
  token. The only anonymous endpoints are `GET /api/v1/health` and
  `GET /api/v1/ready`. Auth-exemption decisions use the ASGI scope path,
  never `request.url`, so a crafted Host header (Starlette BadHost,
  CVE-2026-48710) cannot shift a protected path into the exempt set.
  Dependencies are pinned past that CVE (fastapi 0.133.1 / starlette 1.3.1).
- **Login rate limiting**: 5 failed attempts / 300 s per (username, IP) plus
  a 20 / 300 s per-IP ceiling (429, generic body). In-memory, per-process.
- API docs/OpenAPI are **off by default** (`NIMBUSOPS_DOCS_ENABLED`).

## Agent enrollment and credentials

- Default enrollment mode is **bootstrap**: an operator issues a single-use,
  hostname-scoped, short-TTL bootstrap token; only its peppered hash is
  stored. The legacy shared-token path is explicit opt-in
  (`NIMBUSOPS_ENROLLMENT_MODE=legacy`) with an entropy-checked token, and
  `disabled` turns enrollment off entirely.
- The anonymous enrollment endpoint is **rate limited** per IP and globally.
- Agent tokens are stored as peppered hashes; credential rotation has a
  bounded grace period; revocation and re-enrollment are operator actions
  with audit events. The agent identity file is mode 0600 (POSIX) and is
  never silently replaced.
- `NIMBUSOPS_TOKEN_PEPPER` (≥32 chars) is mandatory in bootstrap mode so
  token hashing/CSRF keying is never coupled to the rotatable enrollment
  token. Changing the pepper invalidates existing token hashes.

## SSH provisioning

Automatic setup provisions agents over SSH from operator-registered targets:
host keys are pinned/verified (TOFU only through the explicit challenge
flow), the agent release bundle is downloaded over HTTPS and verified
against the pinned SHA-256 (`AGENT_RELEASE`/`AGENT_SHA256` in
`backend/app/provisioning/ssh.py`, mirrored in the frontend), the bootstrap
token travels via stdin/tmpfs (never argv), and install phases are recorded
as evidence. Provisioning is ADMIN-only and audited. The bundle in
`frontend/public/releases/` must always match the pinned digest and the
agent source in this repo (enforced by `test_tls_release.py`).

## Data honesty signals

- **Degraded deploys**: if the container starts but the HTTP probe never
  returns 200 before the deadline, the operation finishes SUCCEEDED with
  `result.degraded=true`, surfaced as `degraded` on operation/application
  API responses and labelled in the UI — never a clean success.
- **Inventory**: managed-only snapshots carry
  `incomplete`/`truncated`/`managed_only`/`total_containers`; the UI labels
  partial snapshots instead of implying a full container list. Unmanaged
  containers on a host are never reported.
- Unknown outcomes stay UNKNOWN; results are fenced by claim generation so
  stale redeliveries cannot overwrite recorded evidence.

## Deployment hardening

- `Dockerfile` + `docker-compose.yml`: multi-stage `python:3.13-slim`,
  non-root (uid 10001), read-only root filesystem, `cap_drop: ALL`,
  `no-new-privileges`, loopback-only publish, CPU/memory/pids limits, log
  rotation, persistent `/data` volume, secrets via `env_file`. No Docker
  socket is mounted.
- `deploy/examples/systemd/`: inert, parameterized unit examples
  (API/web/agent telemetry/agent executor) with sandboxing
  (`NoNewPrivileges`, `ProtectSystem=strict`, empty capability sets;
  telemetry unit cannot see Docker). They have **not** been validated with
  `systemd-analyze verify` on a Linux host in this change — see
  `deploy/examples/README.md` for the validation status and token table.
- Backups use the SQLite online backup API with integrity checks and
  retention (`scripts/backup_sqlite.py`, `docs/BACKUP_RESTORE.md`). Back up
  `.env`/pepper separately from database snapshots.

## Known limitations

- Single-worker, single-node SQLite design; rate limiters and the claim
  reconciler are in-process. No HA.
- Distributed credential stuffing across many IPs is bounded only by
  password strength + audit.
- The executor agent necessarily has Docker access on its host (docker
  group); treat executor hosts as disposable/authorized machines.
- Release gates still open: ≥60 min multi-host soak, Ubuntu 24.04 amd64
  acceptance, incident closure. Verdict remains NOT GO until evidenced.
