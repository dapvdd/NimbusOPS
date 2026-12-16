# Full MVP VM acceptance — 2026-11-23

## Scope and authorization

The operator explicitly authorized full access and necessary changes to the
dedicated NimbusOPS test VM `Ubuntu_Server`, including reuse of the historical
guest. This supersedes the fresh-guest-only restriction for this VM, not for other
infrastructure. Preserve prior evidence and use new jobs, tokens, approvals,
database and state. No snapshot restore, historical job replay, main merge or
public exposure is planned.

Frozen software candidate: `c8948098825aced60f07db9be69ce1b6ed5e2950` on
`integration/full-mvp-rc`. Existing local regression results are not rerun or
represented as live VM acceptance.

## Execution checklist

### Continuation provenance and gate classification

Actual tested software SHA: `c8948098825aced60f07db9be69ce1b6ed5e2950`.
Continuation verified HEAD, byte-identical `git archive HEAD` against the retained
archive, and all **339** archived runtime files against that archive (0 mismatches).
Backend reports build `unknown`; that field alone does not establish provenance.
Safe manifest: external `state/continuation-provenance.json`.

**Fresh-host gate remains OPEN.** Independence from the historical guest is
disproved: `DUAL_MODE_REAL_VM_ACCEPTANCE.md` lines 197–203 identifies the same
VirtualBox UUID, MAC and IP. New database/path/token/host identities provide logical
state separation, not an independent guest. Historical state paths remain present;
no pre-run historical-content digest exists, so unchanged historical contents are
not cryptographically proven. All results here are **functional acceptance on a
reused authorized VM**, never fresh-host acceptance.

Continuation checklist (each gate retains this SHA unless explicitly superseded):
- [x] Establish actual runtime provenance and classify fresh-host limitation.
- [x] Controlled backend restart with same-host telemetry and pending-operation recovery.
- [x] Complete queued Docker lifecycle, events/inventory/Engine correlation and timed HTTP/dashboard observations.
- [x] Journaled-result claim redelivery, synchronized terminal result, executor count one.
- [x] Cleanup proof, POSIX regression selection and final independent review.

- [x] Confirm VirtualBox UUID and current guest identity.
- [x] Start the powered-off VM, without restoring a snapshot.
- [x] Connect using existing SSH identity and strict known-host verification.
- [x] Inspect OS, privilege availability, agent units, Docker and free space.
- [x] Establish authenticated administrative access.
- [x] Prepare isolated new backend/state, verified TLS and acceptance identities.
- [x] Run one new Zero-Touch job and retain bounded diagnostics.
- [x] Verify systemd identity, enrollment, telemetry and restart/reconnection.
- [x] Verify real Docker lifecycle, resource isolation and reconciliation.
- [x] Revoke temporary privileges, clean only new owned resources, record verdict.

## Observed evidence

- VirtualBox VM UUID: `5ffbf7c9-616b-4476-83f9-ae577a32bb47`.
- VM initially powered off; `VBoxManage startvm Ubuntu_Server --type headless`
  succeeded. Initial SSH attempt during boot failed; subsequent pinned SSH passed.
- Guest: Ubuntu 24.04.5 LTS, hostname `ubuntuserver`.
- Machine ID: `aad2ec2ba41a4093ba48bf984d1d9f2d`.
- Host-only IP: `192.168.56.107`; MAC `08:00:27:8a:96:d6` matches VM metadata
  and DHCP lease. Bridged guest interface reports DOWN.
- SSH account: `ubuntuserver`, UID 1000, member of sudo group.
- `sudo -n id -u` and `sudo -n -l`: password required.
- No NimbusOPS systemd unit listed; `nimbusops-agent` inactive.
- Docker command not found. Python3, curl and openssl are available.
- Root filesystem: 25 GB total, approximately 21 GB available.
- Historical `/var/lib/nimbusops-acceptance-72a36e9` and
  `/etc/nimbusops-trust` exist; contents were not opened or modified.

## Current gate

Authenticated `sudo -S /usr/bin/id -u` returned UID 0 (exit 0) using the
operator-supplied credential via stdin. The credential is not stored in project
files. Administrative access is no longer blocked.

The first prerequisite command returned exit 1 without diagnostics; its shell
quoting crossed Windows/WSL/SSH boundaries incorrectly. A separately staged,
credential-free script is now running package preparation with explicit output.
Do not interpret the first attempt as a product installer failure.

A clean Git archive of the frozen candidate was extracted into the new WSL path
`/home/david/nimbusops-fullmvp-20261123/source`; final artifact SHA256 matches
`72e14b89a3c0dc407dc46398f8474dd38bd6e41cccdb6d06204df8a744554426`.
An initial text-mode stdin transfer produced CRLF shell errors; binary stdin
resolved that harness issue. No historical runtime or database was reused.

New runtime preparation:

- Installed backend requirements into a separate WSL venv at
  `/home/david/nimbusops-fullmvp-20261123/venv` (system-site-packages enabled;
  pinned backend requirements installed locally, historical venv unchanged).
- Generated a new private acceptance CA and localhost certificate; CA/hostname
  validation via `openssl verify` passed. Private keys remain outside Git.
- New backend uses `state/acceptance.sqlite3`, new protected pepper, bootstrap-only
  enrollment and loopback HTTPS `127.0.0.1:20443`. An external wrapper mounts only
  the frozen release directory; product source is unchanged.
- Strict SSH reverse tunnel exposes only guest `127.0.0.1:20443`. Both WSL and
  guest verified-CA HTTPS `/api/v1/health` returned healthy/database OK.
- WSL negative checks reject an untrusted CA and wrong hostname (exit 0 assertions).
- Docker prerequisite installation is still in progress; a read-only check saw
  `apt-get install` active and Docker not yet active. Do not start another apt job.

Owned long-running shell sessions: backend `sh_2062e006a001zho6atYfGXz11y`, SSH
tunnel `sh_2062e16d3001c5u6Z80xze5NwZ`, package preparation
`sh_2062c286c0017RTw5UDcAMZzXB`. Await package completion notification, do not poll.

No product installer, new provisioning dispatch, sudo-policy change, historical
state mutation or snapshot restore has occurred. FULL_MVP_RC_READY is not established.

## Prerequisites and first new dispatch

Package preparation completed exit 0: Python 3.12.3, Docker Engine 29.1.3,
`docker.service` active. No existing service needed restarting.

Prepared an external harness (`action.py` in the new WSL runtime) around the frozen
product worker. It captures the exact generated installer script without dispatch,
then compares that script byte-for-byte before replacing only the SSH sudo command
with a root-owned one-use launcher. Product installer/token input/timeout and worker
admission/reconciliation logic remain unchanged. This is an explicitly adapted
acceptance harness, not evidence that arbitrary sudo shell execution is permitted.

Protected payload SHA256:
`b2a78097a9dcd932e11676f1745ad6eeb64739eddf1c4ad62966e02cff02c144`.
Launcher `/usr/local/sbin/nimbusops-fullmvp-20261123-install` verifies machine ID,
payload digest and zero arguments; atomically creates a durable `spent` directory
before executing with a fixed clean environment. Root-owned new payload/state live
under `/var/lib/nimbusops-fullmvp-20261123`; CA under
`/etc/nimbusops-fullmvp-20261123/ca.pem`. Historical paths remain untouched.

New sudo drop-in permits only the zero-argument launcher and the two fixed identity
existence checks. Full `visudo -c` passed; `sudo -n id -u` remains denied. The
temporary policy must be removed after dispatch, including on installer failure.

First new dispatch is in progress in shell `sh_20631f032001nwpyxlAFfrY9cf`.
Await notification; do not rerun `dispatch`. New job identity is persisted in
`state/job-id`; safe results in `state/job-evidence.json`. Reconciliation may use
`action.py reconcile`, which must never recreate a job or rearm the launcher.
Earlier paragraphs recording no dispatch/policy were accurate at their observation
time and are superseded by this section. Release verdict remains BLOCKED.

## Real VM results

- New job `e8b8795b-e7e7-4b64-8d1b-8fb51ed6d25a`: installer and transport exit 0;
  all seven allowlisted phases observed. Reconciliation reached `SUCCEEDED` with
  `FRESH_TELEMETRY_VERIFIED`, without redispatch.
- Host `f1f850be-0cc9-4c7d-bd48-d4a4cc5fd7f9` enrolled; five real telemetry rows
  observed by 02:19:33 UTC. Docker authorization remains false for this identity.
- Service active/running as `nimbusops-agent:nimbusops-agent`, `--telemetry-only`,
  protected persisted CA. State dir 0700, identity 0600, correct service ownership.
  Service account has no Docker group/socket read access.
- Temporary sudo drop-in removed; full visudo passed; noninteractive launcher
  invocation denied afterward. Spent marker retained root:root 0700.
- Controlled service restart changed MainPID 3353 to 3612; identity checksum
  unchanged, service active, subsequent telemetry stored with same host ID.
- Dedicated temporary Docker executor user `nimbusops-fullmvp-docker` has Docker
  group access; telemetry user was not elevated. Docker access is root-equivalent
  and must be revoked during cleanup, not described as a restricted sandbox.
- Real shipped `DockerExecutor`: DEPLOY/STOP/START/RESTART/INVENTORY succeeded;
  HTTP probe succeeded. Wrong deployment owner rejected without stopping container.
  Container `nimbusops-fullmvp-20261123`, deployment label
  `fullmvp-20261123-isolated`, image ID
  `sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10`.
  Inspect: NanoCpus 250000000, memory/swap 134217728 bytes, PidsLimit 64,
  Privileged false, no mounts, only 127.0.0.1:28080 published.
- Product allowlist uses the mutable tag `nginx:1.27-alpine`; actual image ID was
  captured, not a claim of preapproved immutable-digest image enforcement.
- Initial Docker harness placement under the SSH user's private home denied the
  executor file access; relocated root-owned script to executor state directory.
  First attempt never invoked Docker. This was a harness permission issue.
- Executor evidence: guest `/var/lib/nimbusops-fullmvp-docker/live-evidence.json`.
  This proves the shipped executor against real Engine, not yet the integrated
  backend queue/agent worker or interrupted-result recovery against Engine.
- A 45-second UID-scoped OUTPUT rejection only for telemetry agent TCP/20443 is
  running in shell `sh_20634402d001UTDQ7QOFBydJlx`; EXIT trap removes the rule.
  Await completion and verify fresh telemetry afterward. Never add another rule
  to repeat this pending check.

Next: verify outage cleanup/reconnection; integrated Docker command/recovery flow;
owned-container and temporary Docker privilege cleanup; final acceptance review.

## Reconnection, queue recovery and cleanup

- Agent-only outage: 02:20:20–02:21:05 UTC. Logs show real heartbeat/telemetry
  ConnectError retries. Service stayed active. Backend subsequently stored same-host
  heartbeat 02:23:03 and telemetry 02:23:04. OUTPUT policy returned to ACCEPT with
  no test rule remaining.
- Separate Docker agent identity `fc6c5eec-d844-4e5d-b6de-63756fdd0295`, hostname
  `fullmvp-docker-20261123`, enrolled over verified HTTPS under dedicated executor
  account. This is a logical second identity on the same VM, not a second VM.
- Operator-side service harness enabled Docker only for that new identity and
  created deployment `18032e75-ae7b-4413-ac0a-07aba02cdfc4`, operation
  `b17fb251-10dc-4e70-8567-4bb1ecf7a4ae` using real backend service functions.
  Creation did not exercise browser/API authorization; polling and result delivery
  used real HTTPS agent endpoints and shipped Sender/CommandWorker/DockerExecutor.
- Controlled result-delivery adapter returned failure before HTTP submission;
  shipped FileOutcomeStore retained the real execution outcome. A fresh Python
  process delivered it to the backend, emptied journal, and left exactly one line
  in executor-calls for this operation. This is process-restart recovery with injected
  delivery failure, not an observed real network loss during Docker result delivery
  and not proof of claim-generation redelivery or exactly-once execution.
- Backend operation SUCCEEDED, running container; initial HTTP availability evidence
  was explicitly `http_ok=false`. Later independent loopback curl returned 200.
  Preserve that initial result: immediate application readiness is not proven.
- Both new containers removed only after checking managed and exact deployment
  labels. Final `docker ps -a` empty. Temporary executor removed from Docker group;
  socket read denied. Docker identity disabled/revoked in new backend; identity and
  outcome evidence retained protected. Telemetry-only agent remains active.
- New database online backup `state/acceptance-backup.sqlite3`: integrity_check OK,
  foreign_key_check empty. Historical database untouched. No restore performed.

## Remaining gates and retained runtime

Verdict remains **BLOCKED**, with substantial real-VM acceptance now recorded.
Still unverified: backend-process restart, integrated queue lifecycle operations
beyond DEPLOY, real interrupted result transport/claim redelivery with Engine,
POSIX permission regression selection, and full acceptance/sign-off review.
Mutable approved image tag versus pre-pinned image policy and immediate HTTP probe
behavior require explicit review; neither is silently counted as passing.

The new backend and loopback SSH tunnel remain running to support continuation;
CA keys, database/backup, agent credentials and pending journals remain private.
Do not stop unrelated Python/SSH processes. Do not rerun dispatch or rearm spent
marker. No product source change, main merge, public exposure or deployment occurred.

## Continuation observations (same candidate SHA)

New authorized logical host `0eff3c8c-ae54-4d8b-98cb-edee5cb92e4f`
(`fullmvp-cont-20261123`), separate temporary executor account/state
`/var/lib/nimbusops-fullmvp-cont`. No old identity was unrevoked. Deployment
`548c64eb-0285-4d6a-9410-63a03ad5ad2e`; DEPLOY operation
`50e024ea-96f6-420c-8775-3d6773f857a4`.

- QUEUED 02:30:43.551159 UTC; CLAIMED/RUNNING generation 1 at 02:30:51.606124.
- Engine StartedAt **02:30:55.837095812 UTC**; first shipped HTTP probe
  **02:30:56.593760**, returned false at **02:30:56.654450**.
- First subsequent observed HTTP 200 request started **02:30:56.708998 UTC**,
  completed by 02:30:56.747977. This is first *observed* 200, not exact readiness
  onset; no retrospective timing is claimed for the earlier run.
- Actual UID-scoped TCP/20443 reject inserted only after FileOutcomeStore persisted
  result. Real Sender submission failed ConnectError at 02:31:11.024167; backend
  still RUNNING/result null, journal retained, executor calls one. Rule removed by
  EXIT trap; verified OUTPUT ACCEPT without rules. Canonical telemetry UID unaffected.
- Controlled SIGTERM of exact owned backend PID 558: original server log confirms
  graceful shutdown. Initial 10-second wait expired while connections drained;
  no SIGKILL used. Restart PID 2359 healthy at **02:32:21.779143 UTC** on same DB.
  Snapshot afterward preserves host IDs, operation RUNNING/generation 1 and events.
- Real Chromium dashboard at **02:36:33.810157 UTC** showed `Running (deploy)` for
  this container, correctly reflecting pending result rather than HTTP readiness.
  Screenshot/text external `fullmvp-cont-dashboard-running.{png,json}`.
- Browser uses a private-CA exception scoped to its context; Vite→backend and
  agent→backend retain CA verification. External loopback HTTPS Vite proxy maps
  browser Origin to the already approved acceptance origin. This is adapted UI
  observation, not production proxy-configuration acceptance.
- POSIX regression: frozen runtime `backend/tests/test_ca_persistence.py` plus
  `agent/tests/test_config.py`: **30 passed**, 1 dependency deprecation warning,
  exit 0. Initial collection lacked psutil; installed frozen agent requirements
  in acceptance venv only. No product patch or artifact rebuild.

Harness issues retained: overlapping commands initially reused one script path;
the waiting shell later parsed overwritten bytes after the agent had correctly
finished with a journaled ConnectError. Subsequent scripts use content-hash paths.
External Vite initially launched from wrong cwd, causing Tailwind config lookup
failure; frontend cwd resolved it. Browser initially reloaded before login finished;
waiting for navigation resolved it. None caused product operation redispatch.

Natural 600-second claim expiry/redelivery verification is currently scheduled
by external `fullmvp-cont-redeliver.py` (owned shell
`sh_2064499e7001CmoffG7Zr6pxb8`); no DB timestamps/settings were altered. Await
notification, do not duplicate this agent poll. Then run queued STOP/START/RESTART,
capture dashboard/inventory/events, and clean the new account/resources.

Scheduling correction: the first redelivery scheduler exited on import (missing
argv) before any poll or state change. Import-safe argv handling fixed in external
harness only; active replacement shell is `sh_206451a39001OEJ6f9GGZm7mZR`.
Same-host telemetry at **02:38:36.126165 UTC** proves reconnection after backend
restart; host ID remains `f1f850be-0cc9-4c7d-bd48-d4a4cc5fd7f9`.

Interpretation rulings:
- Reused VM cannot close fresh-host gate, even with a new database/host identity.
  Cost of treating it otherwise: hidden dependency on historical guest configuration.
- Keep shipped immediate probe behavior and its false result unchanged; later 200
  does not retroactively establish readiness. No production patch is currently made.
- Backend restart recovery may complete through the same pending DEPLOY used for
  redelivery; gates share this operation transparently, not independent executions.
- Operation creation uses backend service functions; browser is read-only VIEWER.
  This closes queue/agent/Engine behavior, not browser write-authorization coverage.
- INVENTORY has no queued operation in the frozen backend (only DEPLOY/STOP/START/
  RESTART are queued). Use shipped read-only inventory plus heartbeat ingestion;
  do not fabricate a queued INVENTORY success.

### Gate continuation results (candidate c8948098825aced60f07db9be69ce1b6ed5e2950)

Backend restart + pending-operation recovery **PASS (functional reused VM)**:
DEPLOY journal delivered at 02:40:56.571106; same operation SUCCEEDED, generation
1, one RESULT event. Natural 600s elapsed, but flush-before-poll beat timeout
reconciliation, so this attempt did **not** exercise claim redelivery (assertion
for generation 2 correctly failed). No duplicate execution. Telemetry after restart
retained canonical host identity. Original shutdown exceeded initial harness wait
but completed gracefully, confirmed by shutdown log; no process forced down.

Queued lifecycle **PASS (functional reused VM)**:

| Action | Operation ID | Events | Result / Engine / app inventory | Dashboard UTC observation |
| --- | --- | --- | --- | --- |
| DEPLOY | `50e024ea-96f6-420c-8775-3d6773f857a4` | CREATED, CLAIMED, RESULT | SUCCEEDED / RUNNING / RUNNING; initial http_ok=false | 02:41:26.924767 Running (HTTP check failing) |
| STOP | `3e45651d-8305-41b8-ba92-0cfd2045b91c` | CREATED, CLAIMED, RESULT | SUCCEEDED / exited / EXITED | 02:41:39.241009 Stopped |
| START | `0f3ce645-d831-4cea-8209-805e2f1655b5` | CREATED, CLAIMED, RESULT | SUCCEEDED / running / RUNNING | 02:41:47.264969 Running |
| RESTART | `a39ea0e7-664f-4407-ac8d-05e6f1148f81` | CREATED, CLAIMED, RESULT | SUCCEEDED / running / RUNNING | 02:41:58.257932 Running |

Each lifecycle command observed QUEUED, then claim generation 1, terminal SUCCEEDED,
matching container/deployment ownership. Safe structured evidence external
`fullmvp-cont-lifecycle.json`; Engine state and probe timestamps in guest
`observations.jsonl`; dashboard screenshots retained. `SUCCEEDED` means container
execution verified, not necessarily HTTP-ready (false evidence remains visible).

Observed dashboard timestamp discrepancy: reported time label shows e.g.
`2026-11-22 19:40:56 UTC` for backend `2026-11-23 02:40:56` (seven-hour shift).
The wall-clock observation time above comes from independent UTC clock, not this
display. Review needed; do not use displayed reported timestamp as exact probe time.

Second redelivery trial uses explicitly configured acceptance
`NIMBUSOPS_OP_CLAIM_TIMEOUT_SECONDS=15` (was default 600); exact candidate code and
DB unchanged. Backend gracefully restarted PID 2359→3382, healthy 02:42:37.635400.
This configuration must be restored to default after trial. A read-only command
poll will reclaim without executing before the journal worker resumes, ensuring
new generation is observed. This is a controlled claim-only agent restart boundary,
not a claim that the normal worker always polls before flushing results.

### Redelivery gate: PASS (functional reused VM, configured 15s claims)

Operation `b7b41554-2bef-48a0-935b-4fbe69c1b1a1` (RESTART), same deployment:

1. CREATED 02:42:44.972255; CLAIMED generation 1 at 02:42:46.206680.
2. Shipped executor ran once, outcome durably journaled before transport failure.
   Actual interrupted Sender submission at 02:42:53.191239 reported
   `RemoteProtocolError` (not injected return value).
3. Natural configured expiry: REQUEUED_TIMEOUT 02:43:04.732130; read-only poll
   CLAIMED generation 2 at 02:43:04.739130, no executor in that process.
4. Fresh journal worker attempted generation 1; backend rejected status RUNNING,
   journal retained. Its poll saw no available command while generation 2 was
   held. Assertion expecting immediate generation-2 completion correctly failed.
5. Subsequent natural expiry: REQUEUED_TIMEOUT 02:43:20.066396; normal worker
   polling CLAIMED generation 3 at 02:43:20.075347. Stored result updated to this
   generation and accepted; RESULT 02:43:20.096166, SUCCEEDED. Journal empty.
6. Five total executor-call lines for five distinct operations; this RESTART ID
   appears **exactly once**. One RESULT event, same stored RUNNING/http_ok=true
   outcome synchronized to backend. Exactly-once across execution-before-journal
   crash remains explicitly unclaimed.

The trial's assertion assumed generation 2; actual evidence proves generation 3
after an additional valid lease expiry, not a failure to synchronize. No terminal
result overwritten, no operation re-created, no executor rerun.

Safe evidence committed with documentation when approved:
`FULL_MVP_VM_CONTINUATION_EVIDENCE_2026-11-23.json` contains candidate SHA, sanitized
timestamp observations, executor calls, Engine states/probes, final operation/event
and app-inventory snapshot (no tokens/password/private keys). External raw harness
and protected guest state retained for audit, not bundled with project secrets.

### Cleanup proof

- Read-only shipped inventory + real HTTPS heartbeat at 02:43:37.093714 reported
  container `c020bdbaca70`, managed=true, deployment
  `548c64eb-0285-4d6a-9410-63a03ad5ad2e`, running, matching Engine and app inventory.
  There is no queued INVENTORY operation in this candidate.
- Removed only `nimbusops-nginx-demo-0eff3c8c` after verifying both exact managed
  and deployment labels; final Docker list empty.
- Temporary `nimbusops-fullmvp-cont` Docker group membership removed, fresh-user
  socket-read test denied. Host identity disabled/revoked, never old identity
  unrevoked. Account retained with private 0700 state, 0600 identity/journal for audit.
- Pending journal `{}`; executor calls five unique IDs; OUTPUT ACCEPT/no test rules;
  installer sudo drop-in absent; telemetry systemd service active.
- Backend claim timeout restored to default 600, graceful PID 3382→3525, healthy
  02:44:06.048550 UTC. Original acceptance backend/tunnel remain for continuation.
- External read-only viewer/proxy and copied TLS material require final local
  cleanup below; no production deployment or historical state replay occurred.

### Remaining release gates

**BLOCKED** remains mandatory: fresh-host independence not established (same VM),
dashboard UTC timestamp discrepancy requires review, mutable image-tag policy and
target executor/proxy profile need sign-off. No production code patch was made;
there is no new software candidate SHA. Local docs/evidence are not a release.

Final local cleanup: read-only temporary viewer and its sessions deleted; owned
loopback UI proxy stopped after exact PID/command-line check; temporary Windows
TLS copies and viewer-secret file removed. Original protected WSL TLS remains
for retained backend/tunnel. Online `continuation-final-backup.sqlite3` integrity
and foreign-key checks passed. External screenshots retain only sanitized UI data.

## Final independent evidence review

Read-only fresh-context review found no Critical issues; confirmed all three
functional scenarios supportable with the stated harness/reused-VM qualifications.
No secrets observed in the sanitized documentation/JSON. **Release stays BLOCKED**.

Important open findings:
1. Fresh-host independence absent; new state does not waive that gate.
2. Dashboard offsetless date parsing (`frontend/src/lib/format.ts`) is consistent
   with the observed seven-hour UTC display error. Product remediation requires a
   regression-first patch, new candidate SHA and affected UI/time gates rerun.
   This acceptance-only continuation makes no such patch or fixed claim.
3. WSL/backend and guest clocks were not calibrated. Evidence includes backend
   START completion 02:41:43.305154 preceding guest executor observation
   02:41:43.426203. Treat timestamps as source-specific observations; do not infer
   exact cross-host event ordering/latency. Container/probe timings are same-guest
   observations; exact cross-host timing gate remains open pending calibration.

Minor limitation: sanitized JSON is not a self-contained replay bundle; some raw
restart/provenance/dashboard/cleanup artifacts remain protected externally. The
checklist has been reconciled, while earlier chronological observations remain.

Ruling: do not patch the time contract in this evidence continuation; retain the
Important finding and BLOCKED verdict rather than silently changing the frozen
candidate. Cost if deferred beyond sign-off: misleading operator UTC chronology.
Final review/sign-off is performed as an evidence review, not release approval.
