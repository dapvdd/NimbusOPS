# Environment reference

Canonical list of environment variables read by the code. Backend settings
live in `backend/app/core/config.py` (prefix `NIMBUSOPS_`, optional `.env`
file); agent settings in `agent/nimbusops_agent/main.py` / `config.py`.
Anything not listed here is not read by the current code.

## Backend (control plane)

| Variable | Default | Meaning |
|---|---|---|
| `NIMBUSOPS_ENROLLMENT_MODE` | `bootstrap` | `bootstrap` (single-use hostname-scoped tokens only), `legacy` (shared enrollment token for new hosts, explicit opt-in), or `disabled` (no enrollment). |
| `NIMBUSOPS_TOKEN_PEPPER` | — (required in bootstrap mode) | ≥32 chars. Mixed into stored agent/session/bootstrap token hashes and the CSRF key. Set once and keep stable: changing it invalidates existing token hashes. |
| `NIMBUSOPS_ENROLLMENT_TOKEN` | empty (legacy path off) | Legacy shared secret. In legacy mode it must pass the entropy check (≥32 random chars, e.g. `openssl rand -hex 32`). |
| `NIMBUSOPS_DATABASE_URL` | `sqlite:///./nimbusops.db` | Relative SQLite paths resolve against `backend/`. Absolute: `sqlite:////abs/path.db` (four slashes). |
| `NIMBUSOPS_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated exact origins. `*` is rejected at startup. |
| `NIMBUSOPS_BROWSER_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Exact origins allowed to send cookie-authenticated mutations (CSRF origin check). |
| `NIMBUSOPS_SESSION_COOKIE_SECURE` | `true` | `Secure` flag on session/CSRF cookies. Set `false` only for an explicitly loopback HTTP preview. |
| `NIMBUSOPS_OPERATOR_SESSION_TTL_SECONDS` | `43200` (12 h) | Absolute operator session lifetime. |
| `NIMBUSOPS_OPERATOR_SESSION_IDLE_SECONDS` | `1800` (30 min) | Idle timeout; must not exceed the TTL. |
| `NIMBUSOPS_DOCS_ENABLED` | `false` | Enables `/api/docs` + `/api/openapi.json`. Off by default; local development only. |
| `NIMBUSOPS_STALE_THRESHOLD_SECONDS` | `90` | Host ONLINE→STALE threshold. |
| `NIMBUSOPS_OFFLINE_THRESHOLD_SECONDS` | `600` | Host STALE→OFFLINE threshold; must exceed the stale threshold. |
| `NIMBUSOPS_TELEMETRY_RETENTION_ROWS` | `1440` | Telemetry rows retained per host. |
| `NIMBUSOPS_CREDENTIAL_ROTATION_GRACE_SECONDS` | `300` | Grace period for rotated agent credentials. |
| `NIMBUSOPS_OP_CLAIM_TIMEOUT_SECONDS` | `600` | RUNNING operation claim timeout before reconciliation. |
| `NIMBUSOPS_BOOTSTRAP_TOKEN_TTL_SECONDS` | `600` (max 3600) | Default bootstrap token TTL. |
| `NIMBUSOPS_LOGIN_RATE_LIMIT_ATTEMPTS` | `5` | Failed logins per (username, IP) per window. |
| `NIMBUSOPS_LOGIN_RATE_LIMIT_WINDOW_SECONDS` | `300` | Login rate-limit window. |
| `NIMBUSOPS_LOGIN_RATE_LIMIT_IP_ATTEMPTS` | `20` | Failed logins per IP per window (ceiling). |
| `NIMBUSOPS_ENROLLMENT_RATE_LIMIT_ATTEMPTS` | `60` | Enrollment attempts per IP per window. |
| `NIMBUSOPS_ENROLLMENT_RATE_LIMIT_WINDOW_SECONDS` | `300` | Enrollment rate-limit window. |
| `NIMBUSOPS_ENROLLMENT_RATE_LIMIT_GLOBAL_ATTEMPTS` | `100` | Enrollment attempts globally per window. |
| `NIMBUSOPS_MAX_REQUEST_BODY_BYTES` | `1048576` | Larger request bodies get 413. |
| `NIMBUSOPS_AUDIT_RETENTION_DAYS` | `90` | Audit/host-event retention pruning. |
| `NIMBUSOPS_SESSION_RETENTION_DAYS` | `30` | Expired session retention pruning. |
| `NIMBUSOPS_OPERATION_RETENTION_DAYS` | `90` | Terminal operation retention pruning (active rows never pruned). |
| `NIMBUSOPS_BUILD_SHA` / `NIMBUSOPS_BUILD_BRANCH` | unset | Build identity reported by `/health`; falls back to the git checkout, else `dev — unbuilt`. Set these in container builds. |
| `NIMBUSOPS_SSH_TARGETS_FILE` / `NIMBUSOPS_SSH_PROFILES_FILE` | unset | SSH provisioning target/profile JSON (see `deploy/examples/ssh-targets.example.json`). |
| `NIMBUSOPS_PROVISIONING_ORIGIN` | unset | Public origin agents download the release bundle from during SSH provisioning. |
| `NIMBUSOPS_PROBE_CA_FILE` | unset | CA file for provisioning probes. |
| `NIMBUSOPS_TUNNELS_ENABLED` / `NIMBUSOPS_TUNNELS_SCRIPT` / `NIMBUSOPS_TUNNEL_SPECS_FILE` | unset | Optional tunnel integration (off unless configured). |
| `NIMBUSOPS_AUTO_PREFLIGHT` / `NIMBUSOPS_APPROVAL_TTL_MS` / `NIMBUSOPS_DURABLE_INSTALL` / `NIMBUSOPS_LEGACY_CANCEL_JOB` | unset | Provisioning workflow toggles; leave unset unless following the provisioning runbook. |

Rate limiters are in-process: they assume the single-worker deployment.
Multi-worker scale-out needs shared limiter state first.

## Agent (managed host)

CLI flags override env vars. Secrets are read from env or token files,
never from argv.

| Variable / flag | Default | Meaning |
|---|---|---|
| `NIMBUSOPS_AGENT_SERVER_URL` / `--server-url` | `http://127.0.0.1:8000` | Control-plane base URL. Plain HTTP to a non-loopback host is **rejected** (see below). |
| `NIMBUSOPS_AGENT_BOOTSTRAP_TOKEN` / `--bootstrap-token-file` | — | Single-use bootstrap token for first enrollment / re-enroll. |
| `NIMBUSOPS_AGENT_ENROLLMENT_TOKEN` / `--enrollment-token-file` | — | Legacy shared token; only works against a server in legacy mode. Exactly one of bootstrap/legacy may be supplied. |
| `NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP` / `--allow-insecure-http` | `false` | DEV ONLY opt-in: allow plain HTTP to a non-loopback server (agent token and commands exposed on the path; loud warning logged). |
| `NIMBUSOPS_AGENT_CA_BUNDLE` / `--ca-bundle` | unset | PEM CA bundle for control-plane TLS. Requires an `https://` server URL. |
| `NIMBUSOPS_AGENT_HOSTNAME` / `--hostname` | system hostname | Exact enrollment hostname selected in the dashboard. |
| `NIMBUSOPS_AGENT_STATE_FILE` / `--state-file` | `~/.nimbusops/agent.json` | Persisted identity (host_id + agent token), mode 0600 on POSIX. |
| `NIMBUSOPS_AGENT_INTERVAL` / `--interval` | `30` | Heartbeat/telemetry interval seconds (5–3600). |
| `NIMBUSOPS_AGENT_ENVIRONMENT` | unset | Optional `PRIVATE` / `PUBLIC-CLOUD` classification hint. |
| `NIMBUSOPS_AGENT_PROBE_DEADLINE_SECONDS` | `30` | Deploy HTTP probe deadline; expiry yields SUCCEEDED + `result.degraded=true`. |
| `--telemetry-only` | off | No Docker inventory, no command polling/execution. |
| `--once` / `--reenroll` / `--apply-credential-file` | off | One-shot modes (testing / re-enrollment / credential rotation). |

## Breaking changes (audit integration)

- Enrollment defaults to `bootstrap`; the legacy shared-token path only runs
  with `NIMBUSOPS_ENROLLMENT_MODE=legacy` and an entropy-checked token.
- `NIMBUSOPS_TOKEN_PEPPER` (≥32 chars) is mandatory in bootstrap mode.
- The agent refuses plain HTTP to non-loopback control planes unless
  `NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP=true` is set explicitly.
- Read endpoints require an operator session/Bearer token (`require_read`);
  only `/api/v1/health` and `/api/v1/ready` are anonymous.
- API docs/OpenAPI are off unless `NIMBUSOPS_DOCS_ENABLED=true`.
- Operator sessions idle-expire after 30 minutes by default.
- Agent inventory is managed-only and carries
  `incomplete`/`truncated`/`managed_only`/`total_containers`; deploys that
  never probe HTTP 200 finish SUCCEEDED with `degraded=true`.
