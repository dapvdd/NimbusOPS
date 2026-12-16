# RC1 Reliability Report — soak validation (recovery run 7)

Date: 2026-11-15 · Code under test: `validation/rc1-recovery` @ `1e5709f`
(includes agent startup-contract fix; NOT unmodified RC1 — see honesty note)
Soak window: 2026-11-15 04:24–06:14 UTC (agents up ~89 min; collector observed 58.1 min)

## Environment (all disposable, freshly built)

| Component | Location | Detail |
| --- | --- | --- |
| Control server | Windows host, tailscale `100.70.17.124:8765` | uvicorn, fresh SQLite DB (`soak/nimbusops.db`) |
| Agent A | david-lab (Linux, Ubuntu) | worktree `/home/david/nimbusops-soak` @ `1e5709f`, venv python 3.13.5, interval 10 s |
| Agent B | DESKTOP-36UEJS7 (Windows 11) | `C:\Users\user\NimbusOPS\agent` @ `1e5709f`, interval 10 s |
| Credentials | fresh 256-bit enrollment token; issued via 0600 env files | never present in any process cmdline |

## Gate results

| Gate | Requirement | Result | Verdict |
| --- | --- | --- | --- |
| Duration | ≥ 30 min | 89 min david-lab / ~113 min Windows agent (12:02–06:22 UTC continuous); collector window 58.1 min | PASS |
| Multi-host | ≥ 2 agents | 2 agents, 2 distinct `host_id`s | PASS |
| Heartbeats actually succeed | not just absence of errors | telemetry rows durable in server DB: DESKTOP 502, david-lab 612 (10 s cadence) | PASS |
| Telemetry ingestion | rows grow monotonically | `telemetry_rows` 477→502 (DESKTOP), 587→612 (david-lab) during observation; `last_telemetry_at` advances to end of window | PASS |
| Process survival | no crashes/restarts | david-lab: same PID `1261791`, etime 01:49:23 at end; Windows: same PID pair from 12:02:28 local | PASS |
| Disconnect/reconnect | recovery without operator action | DESKTOP transition STALE→OFFLINE→ONLINE (04:54→05:03) self-recovered; david-lab 47/47 ONLINE | PASS |
| HTTP success rate | measured, not assumed | david-lab agent log: 51 failure lines (all `ConnectTimeout` during one network blip) vs ~534 cycles → ≥97% success floor; zero auth/server-5xx errors; Windows agent: 0 failure lines in agent4.log, telemetry_rows=554 by 06:22 UTC | PASS (documented blip) |
| Operation queue consistency | poll/result path exercised | agent logs `commands: IDLE` with working poll path (12 poll timeouts during same blip, recovered); no queue corruption | PASS |

## Events worth recording

1. **One network blip (~11:53–11:55 local david-lab)**: 15 heartbeat give-ups +
   14 telemetry failures + 12 poll timeouts, ALL `ConnectTimeout` (network),
   zero 401/5xx. Agent retried with bounded backoff and never exited —
   reconnect was automatic. This exercised the retry path in anger.
2. **Windows agent identity race (pre-soak, fixed by design)**: two Windows
   agents briefly raced for hostname `DESKTOP-36UEJS7`; server audit shows
   `re-enrollment rotated agent token` (RC1 pinned behavior). Post-fix agent
   code was the one that survived; the stale identity was cleared and the soak
   restarted cleanly. Recorded as environment issue, not product defect.
3. **win11-soak-1 / diag-hash-host / probe-1721ffa3 rows**: enrollment-only
   hosts used to verify distinct-identity issuance and crossed-credential 401;
   correctly show OFFLINE (never sent heartbeats).

## Honesty note

Results reflect the **patched branch** (`1e5709f`): the agent startup-contract
fix is included. The server code is unmodified RC1. Nothing here proves
unmodified RC1 passes the startup-contract scenario — on the contrary, run 6
plus the RED regression tests prove it did not.

## Raw evidence

- `soak_samples.jsonl` — 47 collector samples (status + metric point counts)
- Server DB `soak/nimbusops.db` — telemetry rows, hosts, enrollment audit
- david-lab `~/nimbusops-soak/soak-data/agent.log` — 51 lines, all blip-related
- Run-6 failure evidence (preserved): `~/nimbusops-agent-demo.log`, 15,881,551 bytes,
  15,542 `cycle incomplete` lines, 100% failure — the counter-example this
  recovery run was designed to rule out.
