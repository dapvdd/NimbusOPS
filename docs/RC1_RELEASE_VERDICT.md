# RC1 Release Verdict

Date: 2026-11-15 · Verdict basis: runs 6–7 + unit gates · Code: `v1.0.0-rc1` (`965be27`) + fix branch `validation/rc1-recovery` (`1e5709f`)

## Verdict: CONDITIONAL GO

RC1 is releasable as `v1.0.0` **conditional** on shipping the agent
startup-contract fix (`1e5709f`) — either as a post-tag patch release
(`v1.0.1`) or by moving the tag per owner decision. The tag itself remains
immutable per mission constraints; this report does not move it.

## What was validated on unmodified RC1

| Area | Result |
| --- | --- |
| Backend suite @ `965be27` | 148 passed, 1 warning (pre-existing anyio deprecation) |
| Agent suite @ `965be27` | 62 passed (incl. contract-compat pins) |
| Server enrollment/heartbeat/telemetry semantics | exercised live, behaves per pinned contract (see known gap R-3) |
| Docker/authz/operations suites | included in the 148 |

## What FAILED on unmodified RC1 (drives the condition)

1. **Agent startup contract** (`agent/nimbusops_agent/config.py`): an agent
   with a stored identity could not start without an enrollment token, and
   `main()` crashed with a traceback instead of exit code 2 on invalid config.
   Proven by run 6 (agent down since Nov 9) + RED regression tests
   (`test_config_allows_empty_token_when_identity_file_exists`,
   `test_main_returns_exit2_on_config_error`). Fixed in `1e5709f`; post-fix
   suites: agent 62 passed, backend 148 passed.
2. **Enrollment identity semantics (known, accepted)**: hostname-keyed
   credential takeover is pinned RC1 behavior (R-3 / O5, Phase 4 removal
   planned). Documented, regression test added on the fix branch pinning the
   Phase-4 target; NOT treated as an RC1 defect.

## Multi-host real-world validation (run 7, patched agent + RC1 server)

- 2 hosts (Ubuntu david-lab + Windows 11), ≥89 min, 10 s cadence
- Telemetry durable: 554 (DESKTOP) + 612 (david-lab) rows by window end; both hosts ONLINE
- Reconnect after network blip: automatic, zero auth errors, ≥97% cycle success
- Windows agent: zero failure lines across its entire runtime
- Full detail: `RC1_RELIABILITY_REPORT.md`

## Security acceptance

- Run-6 exposure contained and remediated (3 surfaces, all redacted/dead)
- Rebuilt disposable env with fresh credentials; hygiene enforced (no argv secrets)
- Full detail: `RC1_SECURITY_ACCEPTANCE.md`

## Conditions of the GO

1. Ship `1e5709f` (agent startup contract) with the release — `v1.0.1` or tag
   move per owner. Re-running the full suite on the release commit is required
   before publish (expected green: same tests as this branch).
2. Do not publish the legacy shared-token path as a long-term enrollment story:
   R-3/O5 removal stays on the Phase 4 plan.
3. Keep the credential-hygiene rule (no secrets in argv) in all future harnesses.

## Release checklist status

| Item | Status |
| --- | --- |
| Unit gates on RC1 | DONE (148 + 62 passed) |
| Fix branch with regression tests | DONE (`1e5709f`) |
| Multi-host soak ≥30 min | DONE (89 min, 2 hosts) |
| Security acceptance | DONE |
| Tag decision (v1.0.1 vs tag move) | OWNER DECISION REQUIRED |
| Push/merge/retag | NOT DONE (per mission constraints) |
