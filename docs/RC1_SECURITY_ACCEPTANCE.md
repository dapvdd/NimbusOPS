# RC1 Security Acceptance — credential exposure recovery

Date: 2026-11-15 · Executor: inline recovery session · RC1 tag untouched
Related: run 6 invalidation, `RC1_REAL_WORLD_VALIDATION.md` (recovery actions)

## 1. Incident summary (run 6, 2026-11-09 → 2026-11-12)

Disposable test credentials for the NimbusOps validation env on david-lab were
exposed through three surfaces:

| Surface | Material | Exposure vector | Status at discovery |
| --- | --- | --- | --- |
| `~/nimbusops-validation/agent.env` | enrollment token (len 32, sha256 `aca2887ab3f0fb0f`) | world-readable-by-owner file, value in cleartext | live since Nov 9 09:06 |
| bash wrapper cmdline (PID 1825799) | enrollment token (len 64 hex, sha256 `0bc7fafc2b6e98cc`) | `T=$(echo <b64> \| base64 -d)` visible to any local user via `/proc/<pid>/cmdline` | live Nov 9 → Nov 15 |
| `~/.nimbusops/agent.json` | agent credential (len 43, sha256 `3519866333a27769`) | 0600 file, but value persisted beyond credential lifetime | live since Nov 9 19:34 |

All three values are DISTINCT (verified by sha256 comparison, values never
printed). Scope: disposable NimbusOps test env only — no production, no
SPECTRA/MAMMON/DCC credentials involved.

Additional run-6 defect found during recon: the wrapper hardcoded
`NIMBUSOPS_AGENT_SERVER_URL=http://127.0.0.1:8000` while the control server was
dead — the resulting 15,542-cycle 100%-failure log is preserved as evidence
(`~/nimbusops-agent-demo.log`, 15,881,551 bytes).

## 2. Containment & remediation (all completed 2026-11-15)

| # | Action | Verification |
| --- | --- | --- |
| 1 | Killed run-6 agent (1825805) + wrapper (1825799) | `pgrep nimbusops_agent.main` → NONE-RUNNING; `/proc/1825799/cmdline` gone |
| 2 | Redacted both files in place, structure preserved | `agent.env`: `NIMBUSOPS_AGENT_ENROLLMENT_TOKEN=<REDACTED len=32 sha256=aca2887ab3f0fb0f>`; `agent.json`: `agent_token: <REDACTED len=43 sha256=3519866333a27769>` |
| 3 | Verified no token copies remain on david-lab | grep over `~/nimbusops-validation/`, `~/.nimbusops/`, `/tmp` → CLEAN |
| 4 | Purged recon scripts from `/tmp` | `TMP-CLEAN-CONFIRMED` |
| 5 | Fresh env: new enrollment token (256-bit), new DB, new identities | old tokens are dead: no server holds their hashes (old DB gone; new DB minted fresh) |
| 6 | New credential hygiene: token only ever in 0600 env file; launched via `exec env` (never argv); launcher script on david-lab contains no secret | `agent_launcher.sh` secret-free; `/proc/<pid>/cmdline` of running agents contains no token (argv = `-m nimbusops_agent.main` only) |

Server-side revocation note: the run-6 control server and its DB no longer
exist (nothing listens on david-lab:8000; no `nimbusops.db` anywhere on that
disk). The exposed tokens therefore have no live verifier — there is nothing
to revoke; their compromise is moot. The rebuilt env mints entirely new
material.

## 3. Credential lifecycle in the rebuilt env (run 7)

- Enrollment token: generated at server start, stored 0600 on Windows only,
  transferred to david-lab through an SSH-session env file (0600), never on any
  command line, never printed, never logged.
- Agent identity tokens: returned once by `POST /agents/enroll`, stored in
  `agent.json` (0600 POSIX / user-profile NTFS), used only as
  `Authorization: Bearer` headers.
- Verified isolation: wrong token → 401; crossed credential → 401; both
  re-verified in run 7 smoke probe and unit suite.

## 4. Residual risks & follow-ups (Phase 4 candidates, not RC1 blockers)

1. **R-3 (known, accepted by design O5)**: legacy shared-token re-enrollment
   still rotates a live host's credential. Regression test
   `test_two_hosts_same_hostname_source_distinct_identities` now pins the
   desired Phase-4 behavior; it fails against RC1 server code by design and
   documents the accepted gap.
2. **File-based env on shared hosts**: acceptable for disposable envs; production
   should use a secret manager or at minimum tmpfs.
3. **argv hygiene is now a hard rule**: any future harness launcher MUST pass
   secrets via env/file; add a CI grep for `ENROLLMENT_TOKEN=.*\$` patterns in
   shell scripts (recommended).

## 5. Evidence integrity

- No credential value appears in this document, in any session log, or in any
  command output; only sha256 prefixes and lengths are recorded.
- Run-6 failure evidence preserved unmodified (`~/nimbusops-agent-demo.log`).
- The "171/171" string cited by the original run-6 report was NOT found on
  david-lab disk; the failure pattern (15,542 consecutive failed cycles) is the
  preserved, verifiable equivalent. The original 171-check harness output lived
  only in the lost Windows session and is flagged as unrecoverable.
