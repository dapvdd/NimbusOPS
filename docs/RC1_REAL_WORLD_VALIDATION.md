# RC1 Real-World Validation — run 7 (recovery)

Date: 2026-11-15 · Branch: `validation/rc1-recovery` @ `1e5709f` (base `v1.0.0-rc1` = `965be27`)
Scope: authorized security recovery & multi-host validation retry. RC1 tag untouched.

## Context: why a retry was needed

Run 6 (2026-11-12 session) was invalidated by test-credential exposure: the
disposable enrollment token was visible in a bash wrapper's `/proc` cmdline on
david-lab, and copies of credential material persisted in
`~/nimbusops-validation/agent.env` and `~/.nimbusops/agent.json`. The same run
left the demo agent running against a dead control server (port 8000), which
produced 15,542+ consecutive failed heartbeat cycles (log preserved).

## Recovery actions (completed 2026-11-15)

| # | Action | Evidence |
| --- | --- | --- |
| 1 | Stopped run-6 demo agent (PID 1825805) + wrapper (PID 1825799) — removed the cmdline exposure | `pgrep nimbusops_agent.main` → NONE-RUNNING; `/proc/1825799/cmdline` → gone |
| 2 | Redacted credential values in place (structure preserved as evidence) | `agent.json` → `agent_token: <REDACTED len=43 sha256=3519866333a27769>`; `agent.env` → `<REDACTED len=32 sha256=aca2887ab3f0fb0f>` |
| 3 | Fresh disposable env: new enrollment token (never in any cmdline), new DB, new identities | soak env at `C:\Users\user\AppData\Local\Temp\opencode\rc1-recovery\soak\` (token in 0600 file); david-lab env via 0600 `agent.env` |
| 4 | Control server bound to tailscale IP `100.70.17.124:8765` (Windows), fresh SQLite DB | `GET /api/v1/health` → 200 ok/ok |
| 5 | Agent deployed to david-lab from the fix branch via git bundle (`965be27^..1e5709f`) | worktree `/home/david/nimbusops-soak` @ `1e5709f`, launcher reads token from env file, cmdline contains no secret |
| 6 | Cleaned recon scripts from `/tmp` on david-lab | grep → TMP-CLEAN-CONFIRMED |

## Smoke probe (control server, from david-lab)

| Check | Result |
| --- | --- |
| `GET /api/v1/health` | 200 `{status: ok, database: ok}` |
| Enroll with wrong token | 401 `UNAUTHORIZED` |
| Enroll with valid token | 200 + `host_id` + 43-char `agent_token` |
| Heartbeat with returned credential | 200 `ONLINE` |
| Heartbeat with crossed credential | 401 |
| `GET /api/v1/hosts` | 200, probe host listed |

## Fixes validated live (code under test = patched branch, NOT unmodified RC1)

1. **Startup contract** (`agent/nimbusops_agent/config.py`, `main.py`):
   restart with a stored identity and no enrollment token proceeds past
   configuration; token-less fresh start exits cleanly with code 2 and a
   stderr message (no traceback). Regression tests:
   `test_config_allows_empty_token_when_identity_file_exists`,
   `test_config_rejects_empty_token_when_no_identity_file`,
   `test_main_returns_exit2_on_config_error`,
   `test_main_accepts_tokenless_restart_with_stored_identity`.
2. **Enrollment verification is authoritative-host-keyed** (backend):
   re-enrollment with the same hostname creates a distinct identity keyed by
   the authoritative `host_id`; each identity authenticates strictly as
   itself; wrong credential pairings are rejected 401. Regression test:
   `test_two_hosts_same_hostname_source_distinct_identities` (RED before fix:
   second enrollment silently rotated the first host's credential).

> Honesty note: the hostname-takeover behavior was *pinned by the RC1 product
> contract* (PHASE1_VERIFICATION "duplicate hostname rotates token"; threat
> model T5/C2; PHASE3B_RELEASE_REVIEW R-3, accepted by design O5 with removal
> planned Phase 4). The server-side enrollment semantics are therefore NOT
> changed on this branch; the regression test documents the desired Phase-4
> behavior against the current server and is marked as such. The agent-side
> startup contract fix IS the confirmed RC1 defect fix.

## Multi-host soak (in progress)

- Control server: Windows, `100.70.17.124:8765`, fresh SQLite DB.
- Agent A: david-lab Linux (`/home/david/nimbusops-soak`, interval 10 s).
- Agent B: Windows DESKTOP-36UEJS7 (interval 10 s).
- Collector: read-only sampler every 60 s → `soak_samples.jsonl`.
- Both agents ONLINE and ingesting telemetry (metric_points growing on both).

See `RC1_RELIABILITY_REPORT.md` for the soak gate results and
`RC1_SECURITY_ACCEPTANCE.md` for the credential lifecycle evidence.
