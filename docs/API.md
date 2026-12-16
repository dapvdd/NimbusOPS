# API reference

Base path `/api/v1`. JSON everywhere; errors use a structured envelope
(`{"error": {"code": ..., "message": ...}}`). OpenAPI/Swagger are **off by
default**; enable locally with `NIMBUSOPS_DOCS_ENABLED=true`
(`/api/docs`, `/api/openapi.json`).

## Authentication

- **Browser**: `POST /operators/session/login` sets an HttpOnly
  SameSite=Strict session cookie (12 h absolute, 30 min idle) and returns a
  CSRF token. Cookie-authenticated mutations require `X-CSRF-Token` and an
  allowed `Origin`. `GET /operators/session/csrf` issues/refreshes the CSRF
  token; `POST /operators/session/logout` ends the session.
- **API clients**: `POST /operators/login` returns a Bearer session token;
  send `Authorization: Bearer <token>`. `GET /operators/me` identifies the
  caller; `POST /operators/logout` revokes.
- **Reads require auth** (`require_read`): all GET/HEAD endpoints below need
  a session cookie or Bearer token, except `GET /health` and `GET /ready`.
- **Agents** authenticate with `X-Host-Id` + `Authorization: Bearer
  <agent_token>` on `/agents/*`.
- Login is rate limited per (username, IP) + per IP; enrollment is rate
  limited per IP + globally (429 `RATE_LIMITED`).

## Public / operator reads

| Endpoint | Notes |
|---|---|
| `GET /health` | Anonymous liveness: status, database, version, build. |
| `GET /ready` | Anonymous readiness; 503 with degraded detail as data. |
| `GET /hosts`, `GET /hosts/{id}` | Host list/detail with status + latest metrics. |
| `GET /hosts/{id}/events` | Host audit events. |
| `GET /hosts/{id}/metrics` | Telemetry series (bounded). |
| `GET /hosts/{id}/inventory` | Latest managed-only snapshot: `containers`, `incomplete`, `truncated`, `managed_only`, `total_containers`, `reported_count`, `stored_count`, `observed_at`, `age_seconds`. 404 `INVENTORY_NOT_FOUND` when none. |
| `GET /metrics` | Lightweight operational metrics (authenticated). |
| `GET /templates` | The five approved templates (ports 18080–18084). |
| `GET /applications` | Managed apps with last operation, container state, `http_ok`, `degraded`. |
| `GET /applications/{id}/container-state` | Agent-reported state, never fabricated (`NOT_REPORTED` when unknown), incl. `degraded`. |
| `GET /operations`, `GET /operations/{id}`, `GET /operations/{id}/events` | Operation history (paged: `total`/`offset`). Operation objects carry `result` and `degraded` (true when SUCCEEDED but the HTTP probe never returned 200). |

## Operator mutations (ADMIN unless noted)

| Endpoint | Notes |
|---|---|
| `POST /applications/deploy` | 202; deduplicated per (host, template). |
| `POST /applications/{id}/start` `/stop` `/restart` `/remove` | 202 lifecycle operations. |
| `PATCH /hosts/{id}` | e.g. toggle `docker_enabled` (default off). |
| `POST /hosts/{id}/rotate-credential` | Agent credential rotation with grace. |
| `DELETE /hosts/{id}` | Remove host. |
| `POST /hosts/{id}/re-enroll` | Issue re-enrollment bootstrap token (201). |
| `POST /operators/bootstrap-tokens` | Issue single-use hostname-scoped token (201, shown once). |
| `GET /operators/bootstrap-tokens`, `DELETE /operators/bootstrap-tokens/{id}` | List / revoke. |

## Agent endpoints

| Endpoint | Notes |
|---|---|
| `POST /agents/enroll` | Bootstrap (default), legacy (opt-in), or disabled per server mode. Rate limited. |
| `POST /agents/heartbeat` | Host info + optional inventory snapshot (`containers`, `observed_at`, `incomplete`, `truncated`, `managed_only`, `total_containers`/`total_seen`). Returns `docker_enabled`. |
| `POST /agents/telemetry` | CPU/memory/disk sample; retention-bounded. |
| `POST /agents/commands/poll` | Claim queued operations (fencing `claim_generation`). |
| `POST /agents/commands/{operation_id}/result` | Submit terminal result; `claim_generation` required; stale/terminal redeliveries are acknowledged without overwriting evidence. `result.degraded=true` marks probe-degraded success. |

## SSH provisioning (ADMIN)

`/provisioning/targets` (CRUD + `readiness`/`runner`), `/provisioning/preflight`,
`/provisioning/profiles`, `/provisioning/setup-contract`,
`/provisioning/profiles/{id}/host-key`, `/provisioning/confirm`,
`/provisioning/requests/{idempotency_key}`, `/provisioning/jobs` (+ `retry`,
`administrative-cancellation`, `reconcile`). The agent bundle installed by
provisioning is the SHA-256-pinned debian1 release (Ubuntu 24.04, Debian 12, Debian 13 amd64); see `docs/SECURITY.md`.

## Breaking changes (audit integration)

- Reads that were previously anonymous now return 401 without a session.
- Enrollment defaults to bootstrap; legacy tokens need explicit server mode.
- `/api/docs` and `/api/openapi.json` return 404 unless docs are enabled.
- Operation/application payloads gained `degraded`; inventory payloads
  gained `truncated`/`managed_only`/`total_containers` (additive).
