# Self-service P0 Implementation Plan

> **For agentic workers:** Use executing-plans for inline implementation. Track evidence here.

**Goal:** Administrator can register an Ubuntu target, provision it, observe fresh telemetry, deploy pinned Nginx, and stop/start it from the dashboard.

**Architecture:** Extend existing ADMIN provisioning API, strict SSH transport, durable jobs and pinned installer. Keep credentials in operator-managed profiles; administrators register target connection metadata and explicitly verify SSH identity. Preserve atomic reconciliation and normal deployment queue.

**Tech Stack:** FastAPI/SQLAlchemy, Python agent, React/TypeScript, OpenSSH/systemd/Docker.

**Spec:** User's 2026-11-25 self-service handoff in this session; execution and local commits explicitly authorized without repeated design approval.

## Global constraints
- Preserve historical services, state, failures and unrelated work.
- Confirm previous session has ceased VM work before VM changes.
- Only authorized local Ubuntu_Server may be changed; Azure needs endpoint and authorization.
- No credentials in chat, source, logs or commits. No external push.
- Existing UI identity and pinned templates retained.
- Local demo acceptance does not imply fresh-host or Azure acceptance.

## Review focus
- Unauthorized target registration and browser-supplied credential paths must fail.
- Changed SSH host key, wrong machine, sudo failure and CA access must produce actionable preflight feedback.
- Concurrent target creation and repeated confirmations cannot overwrite identities or create duplicate jobs.
- Uncertain remote outcomes cannot be released merely because a UI requests retry.
- Historical service paths cannot be reused for isolated demo installation.

## Tasks
- [x] Verify HEAD, clean status, reconciliation ancestry and inspect UI → API → SSH.
- [x] Establish old-session inactivity and inspect demo state read-only (previous NimbusOps sessions idle/succeeded before VM work).
- [x] Add registration using operator credential profiles, explicit identity verification and persistent target metadata; test ADMIN boundary, validation, duplicates, persistence and changed trust.
  - Files: backend/app/provisioning/ssh.py, backend/app/api/provisioning.py, backend/app/provisioning/registration.py, frontend/src/api/provisioning.ts, frontend/src/views/TargetRegistration.tsx.
  - Browser sends metadata only; private key/known_hosts/CA stay in `NIMBUSOPS_SSH_PROFILES_FILE`; targets persist in `NIMBUSOPS_SSH_TARGETS_FILE` with exclusive lock and atomic replace.
- [x] Expose safe reconciliation eligibility and dashboard action; test proven versus uncertain outcomes, UI recovery and concurrent requests.
  - `GET /jobs/{job_id}` exposes `reconciliation_allowed`; the UI only offers recovery when backend evidence permits it.
- [x] Correct preflight/install CA, privilege and controller reachability failures with regression tests; verify isolation before live use.
  - Instance namespace isolates service/state/user/install lock; blank instance preserves historical resource names. The generated adapter was proven by executing its exact `python3 -c` payload (caught a missing `re` import before live use).
- [x] Trace and repair executor/Docker enablement blockers with regression tests; retain queue and pinned image.
  - Telemetry-only remains the default and is rejected by deploy with `DOCKER_UNAVAILABLE`; explicit `agent_mode=executor` grants Docker socket access. Heartbeats report `agent_mode`.
- [x] Run backend/frontend relevant suites, type checks and build; review integrated diff.
  - `python -m pytest -q`: 670 passed, 11 skipped, 3 warnings. `npm test -- --run`: 247 passed. `npm run build`: success.
- [ ] Browser rehearsal: register → preflight → provision → fresh telemetry → Docker permission → deploy → Running/HTTP 200 → stop/start, plus actionable failure.
- [ ] Record exact SHA/host/operation/container/digest/HTTP evidence, restart/cleanup instructions and separate local/Azure verdicts; commit documentation.

## Initial evidence
- Integration branch clean at 6b3479be7650539d1e578c23ff7002915dd12118; ed59e03 is ancestor.
- Target GET is sourced exclusively from NIMBUSOPS_SSH_TARGETS_FILE; UI only offers selection, no registration.
- Reconcile POST exists; dashboard action is absent.
- Demo processes observed: uvicorn 53075, Vite 53076, SSH reverse 28443 and local forward 53077. Process presence alone is not health or old-session inactivity proof.
- Parallel recovery worker unavailable: harness reported model unavailable. Inline implementation remains available.

## Decisions recorded in this session

| Decision | Outcome |
|---|---|
| Automatic Setup default mode | `telemetry-only`; browser must send explicit `agent_mode=executor` to grant Docker-equivalent access. Deploy gate rejects telemetry-only hosts with HTTP 409 `DOCKER_UNAVAILABLE`. |
| Historical VM | Use a separate `instance` (e.g. `demo`) so `/var/lib/nimbusops-agent/agent.json`, `/opt/nimbusops-agent`, `nimbusops-agent.service` and the historical user are never reused or overwritten. Blank instance keeps canonical names. |
| Reconciliation | Only allowed when backend evidence says `reconciliation_allowed`; uncertain remote outcomes are never released by a UI request. |
| F13 `app_url` | **ADMIN-configured per-host override**, chosen in this session. Stored as `app_access_url` on the provisioning target (operator-supplied browser URL, validated: http/https, no credentials/query/fragment/`..`). Resolver fails closed to the historical `http://localhost:<port>/`. No container bind, firewall or tunnel is changed implicitly. Example for the existing local forward: `http://127.0.0.1:53077/`. |
| HTTP proof | Agent reports exact `http_status`; HTTP 200 is required for `http_ok`. Dashboard shows the status separately from container state. |
| Pinned artifact | Agent source changes require a new immutable artifact. Current release: `nimbusops-agent-1.0.0rc2-p0-selfservice2-ubuntu24.04-amd64.tar.gz`, SHA-256 `0598a5472e8fcf33ab05805921a3eb18cc57294d51ef63ca1664d401021744a0`; backend and frontend constants agree. |

## Verification evidence

| Check | Result |
|---|---|
| `python -m pytest -q` | 670 passed, 11 skipped, 3 warnings in 172.59s |
| `python -m pytest agent/tests -q` | 173 passed, 1 skipped |
| `python -m pytest backend/tests/test_provisioning_ssh.py backend/tests/test_target_registration.py backend/tests/test_reconciliation_eligibility.py backend/tests/test_provisioning_reconciliation.py -q` | green before final wiring |
| `npm test -- --run` | 247 passed (35 files) |
| `npm run build` | success (`tsc -b && vite build`) |
| Generated installer adapter | executed from `install_script()` output; executor + `instance=demo` yields Docker group/socket access and namespaced service/state; default target keeps all three `--telemetry-only` flags and no Docker reference. |

## Remaining blockers / not yet claimed

- Live Automatic Setup on the historical VM still needs one manual privileged step: local `sudo -n` fails with `sudo: a password is required`. No password will be requested or accepted in chat.
- No live evidence yet for this SHA of Container `RUNNING` + exact HTTP 200, stop/start, or one recovery path. Browser rehearsal remains pending.
- Azure is not claimed: needs endpoint/IP, SSH port, username, auth method and permission to install agent/Docker/demo container.
- Demos must be cleaned up after rehearsal; the F13 override should only point at an already-approved SSH forward or private tunnel.
