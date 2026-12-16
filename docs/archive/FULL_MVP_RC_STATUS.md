# Full MVP release-candidate status

## Verdict: BLOCKED — local integration partially verified

### Replacement freeze batch — 2026-11-25: FAILED security gate

Approved replacement source under evaluation:
`ed59e03ace191db7ba2bcf169a8552c36017ca24`. **NOT FROZEN**: the dependency
security gate returned findings; no new waiver or dependency upgrade was made.
The previous frozen runtime `86f642e8e5b1151055b7d50578ec553fbbc3c03a` and all
historical evidence remain unchanged. This section does not dispose of historical
findings or authorize live acceptance.

| Freeze check | Evidence / result |
| --- | --- |
| Exact source preflight | Clean worktree at ed59e03ace191db7ba2bcf169a8552c36017ca24 before this documentation update |
| Python regression / reconciliation review | Reused for that exact SHA as authorized: 645 passed, 11 skipped, 3 warnings; focused 15 passed; strict mypy service/API passed; independent focused review found no confirmed blocking defect in exit provenance, atomic release, or enrollment races |
| Production build | `npm run build` in frontend: exit 0, TypeScript build and Vite 5.4.21 production bundle, 70 modules |
| Artifact regression | `python -m pytest backend/tests/test_tls_release.py backend/tests/test_rebuild_release.py -q`: 2 passed, 1 dependency warning, exit 0 |
| Artifact provenance / pins | PASS: archive bytes equal Git blob at the evaluated SHA; backend/frontend pins agree; all 11 shipped source files equal candidate Git content after CRLF-to-LF normalization; all 9 wheel hashes equal packaged requirements.lock |
| Dependency security | **FAIL**: requirements audit exit 1 (28 advisory records in 3 packages, 14 distinct package/advisory IDs); actual packaged-wheel audit exit 1 (6 records in 3 packages, 4 distinct package/advisory IDs). Counts include duplicate registry records; not counts of proven exploitable defects |
| npm dependency residual | `npm audit --json`: exit 1, 8 affected packages (5 moderate, 1 high, 2 critical). Existing documented residual in RC2_SECURITY_ACCEPTANCE.md is retained, not expanded into a new waiver |

Verified artifact (retained, not rebuilt):
`nimbusops-agent-1.0.0rc2-fullmvp3-ubuntu24.04-amd64.tar.gz`.
SHA256 `4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e`.
Packaged `requirements.lock` SHA256
`0e30eccf8149ebaaad823e26eae7ec6302d5fc9a3b3921c34c47cfd9a144a23e`.
Helper `prepare-ca.py` SHA256
`aeaa45c348ede5f587e047c93d31f46845571d6aaa560523c179156e973d34a6`.
Source/pin consistency requires no rebuild; rebuilding unchanged bytes would not
resolve vulnerable wheel versions. The artifact ships psutil 6.1.1 whereas
agent/requirements.txt pins 7.0.0: the packaged lock, not the development requirements,
defines the shipped dependency set. Both dependency sets were audited separately.

Reproducible commands, advisory IDs and raw-evidence hashes are recorded in
`FULL_MVP_FREEZE_SECURITY_2026-11-25.md`. Dependency findings are outside the
authorized reconciliation-fix scope. No new reconciliation defect was established;
no executable changes, rebuild, historical DB/job access, VM search, acceptance,
push, merge or deployment occurred. Stop promotion at this failed security gate;
dependency remediation or an explicitly justified release-owner disposition is
required before another freeze decision. There is no final replacement frozen SHA.

### Isolated acceptance runbook review — approval pending

Frozen `86f642e` runbook lines 57-60 and 110-125 permit independent new acceptance
state but require a **new guest/hostname/machine/SSH/operator identity**; no
no-prior-enrollment exception authorizes reuse of `nimbusops-fresh-rc`. Prepare a
new independent VM plus backend/database only after the new packet is approved;
no acceptance was executed in this review. Old database, failed job, HELD
reservation, spent launcher and evidence remain untouched. This is not retry,
ownership release or replacement of failed evidence.

Supported reconciliation of post-INSTALL_ADMITTED pre-enrollment failure remains
an **open product finding**. Runbook recovery rules prohibit redispatch and require
reconciliation; they do not explicitly make recovery of this historical job a
prerequisite for an independent experiment. Passing that experiment alone does
not close the finding or authorize release; mandatory release-owner disposition
and all existing gates remain. If disposition requires a fix, keep BLOCKED and
freeze/approve a new candidate. Proposed identities, isolation, pre-admission
CA/TLS/hash gates and bounded execution/cleanup approval are in
`FULL_MVP_ISOLATED_ACCEPTANCE_APPROVAL_2026-11-23.md`.

### Read-only pre-admission verification — no new VM created

The isolated-approval packet is still **PENDING APPROVAL**. No explicit approval for
new-guest preparation or privileged acceptance exists in the repository, temporary
artifacts or session instructions; this session's directive makes VM work conditional
on preparation already being authorized and acceptance conditional on approval.
Therefore no isolated VM, backend, database, CA, job, token or launcher was created.

Read-only checks performed in this state:
- HEAD `c34ec476f437ff3ef05fa4b095f0319a11bfec06`; runtime diff from frozen
  `86f642e8e5b1151055b7d50578ec553fbbc3c03a` over `backend`/`agent`/`deploy`/`frontend`
  is empty.
- Artifact `nimbusops-agent-1.0.0rc2-fullmvp3-ubuntu24.04-amd64.tar.gz` SHA256
  `4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e` (size 847263),
  matching the frozen pin.
- Frozen `deploy/prepare-ca.py` blob SHA256
  `aeaa45c348ede5f587e047c93d31f46845571d6aaa560523c179156e973d34a6`, matching the
  packet (computed from raw Git blob bytes, not CRLF-converted working copy).
- Pinned `nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8`
  is present in `backend/app/services/deployments.py` and the agent executor allowlist.
- Old VM `NimbusOPS-Fresh-RC-20261123` `fa410fc2-0a17-4d14-9a75-656e8d2af0cf` still
  exists with `VMState="poweroff"`, 2 vCPU / 3072 MiB. No `NimbusOPS-Isolated-RC-20261123`
  VM exists.
- Old live DB and online backup: `PRAGMA integrity_check=ok`; 1 job
  (`fe14c634-b415-41a9-8ebe-eb9b416308f5`, `VERIFYING`/`INSTALL_ADMITTED`,
  `reconciliation_required=1`), 1 ownership (generation 1), 1 bootstrap token, 0 hosts.
- Proposed ports `22253/22443/22444/28091` and prior acceptance ports
  `21443/21444/22243` have no listeners.

These are preparation facts only: **no live acceptance gate is PASS**. Release remains
`BLOCKED` until the packet is approved, the new guest/preflight gates pass, all live
gates and cleanup are evidenced, and release review is complete.

### Latest isolated session — admission held, interrupted preparation

**2026-11-24 30-minute diagnostic follow-up (baseline c7a5d33):** four normal boot
IDs/140 backend-host-bracketed samples captured. Warm guest reboots correlate with
VBox abandoned catch-up debt (98.210 s /39.374 s); cold starts reduce skew but do
not qualify restart stability. Guest logs explicitly prove timesyncd saved-time
startup restoration on boot C; NTP packets 0, tsc active. Initial B/D WSL brackets
also show wall/monotonic discrepancies up to 0.904/0.869 s, included in uncertainty;
not all variation can be attributed to guest. NEM-only root cause unproved. No
justified guest repair, full preflight or acceptance; no admission. New key revoked
with live denial; guest clean poweroff 14:45:41 +07:00, same VM/disk, no media;
controller ports closed, zero admission counts, backup integrity ok. 57 evidence
files hashed/reverified. See `FULL_MVP_DIAGNOSTIC_30M_2026-11-24.md`. Release BLOCKED;
historical disposition unchanged. Recommendation only: separately authorize native
Linux/KVM test environment with reachable time source and validated controller clock.

**2026-11-24 follow-up (authorization 13:37:03 +07:00):** user explicitly
confirmed the complete identity addendum and authorized <=45-minute preparation
plus conditional acceptance. No extra identity approval is pending. Follow-up
normal boots intermittently delayed with clocksource/raid6 trace evidence; a later
normal boot reached running with 0 failed units but journal reported realtime
clock jumped backwards relative to prior entry. Two real backend-host-bracketed
20-sample sets measured rescue/multi-user offset -156.337484 +/-0.271534 s and
subsequent normal-boot offset -70.246456 +/-0.269015 s. No invented numeric skew
threshold; interboot continuity and full live guest preflight remain unproved.
Acceptance NOT STARTED; no job/token/launcher. See
`FULL_MVP_ISOLATED_FOLLOWUP_2026-11-24.md` for raw-evidence references, bounded
session and cleanup results. Historical INSTALL_ADMITTED disposition unchanged.
Follow-up cleanup: session key revoked with live publickey denial, Docker/containerd
inactive, SSH stopped, guest clean poweroff 14:14:59 +07:00. Owned controller PIDs
absent/ports closed; final online backup integrity ok and all admission counts zero;
53 evidence files hashed/reverified. Acceptance unstarted, release still BLOCKED.

**2026-11-24 bounded continuation update:** same existing VM/disk, session began
12:50:11 +07:00, 45-minute cap. Console/SSH machine-ID bytes matched on the same
boot: `61785f842e364f7da14ddc4c09347276`; previous `…03347276` was OCR error.
Normal boot reached running but clocksource warning persisted; later rescue again
showed task traces/implausible raid6 rates. Root cause unproved; stability BLOCKED.
Guest verified registry digest/config linux/amd64 and Docker Engine exact-pin pull
and inspect. No container, executor grant, job, token or launcher created.
Old temporary key removed; fresh strict-key attempt denied with publickey while
sshd listening. Temporary network restored, Docker/containerd/SSH stopped, guest
cleanly powered off at 13:13:25 +07:00; controller ports absent, DB all zero,
online backup integrity ok. Full identity addendum and remaining boundaries:
`FULL_MVP_ISOLATED_IDENTITY_ADDENDUM_2026-11-24.md`.
Await explicit addendum confirmation; boot stability and historical release finding
remain blockers. Earlier unresolved cleanup/identity statements below describe
the interrupted session, superseded only by this bounded continuation evidence.

Additional preparation and conditional acceptance were authorized on 2026-11-24
for frozen `86f642e`. Official SSH installation, strict-key login and actual
backend/proxy TLS/artifact preflight passed. Exact helper blob `aeaa45c3…` was
verified; earlier `bd9b599a…` is its CRLF checkout representation. Full machine-ID
binding remains unresolved: raw SSH `61785f842e364f7da14ddc4c09347276` differs from
prior console OCR transcription `61785f842e364f7da14ddc4c03347276`.

After server restart, resumption at 12:41 exceeded the 09:57 preparation deadline.
No job/token/launcher was created and acceptance never started. Controller owned
processes were absent, fresh DB backup integrity is `ok`, with zero jobs, tokens,
hosts and ownership. Guest is **saved**, not shut down; operator-key revocation,
denial and guest cleanup remain unverified. Boot clock/kernel anomalies and pinned
image readiness remain unresolved. Packet requires identity confirmation before
privileged acceptance. Full ledger/verdict: `FULL_MVP_ISOLATED_SESSION_2026-11-24.md`.
Release and the historical `INSTALL_ADMITTED` finding remain **BLOCKED**.

### Earlier preparation-only approval — transport-only preflight

Preparation-only approval was granted on 2026-11-23. A new VM
`NimbusOPS-Isolated-RC-20261123` (`4daca95f-227c-4900-9ab0-816ae0b86ec6`) was created
and Ubuntu 24.04.5 amd64 installed from the official local ISO. A first session
ended before preflight because console access was unstable. A second, explicitly
approved 30-minute session on 2026-11-24 obtained a root shell through the official
Ubuntu recovery path and completed the transport preflight inside the guest:
machine ID `61785f842e364f7da14ddc4c03347276`, ED25519 fingerprint
`SHA256:WORw5DO8tav95RLFrogjAgWlWAV6dVGyuvmfTxk7ftg`, root-controlled CA staging,
frozen helper (`bd9b599a…`) exit 0, and TLS health plus frozen artifact SHA256
`4d9e74a1…` over `https://localhost:22444`. This is **transport preflight only**,
not a live backend or acceptance gate. `openssh-server` is absent (`SSHD_MISSING`,
ssh inactive), so no TCP/22 listener exists and the Windows/WSL path was not tested.
No job, token, launcher, backend, database, privilege grant or container was created;
no admission was attempted. The VM is powered off with its disk preserved; temporary
host servers were stopped. Old VM, database, failed job, HELD ownership, spent
launcher and evidence are untouched. Facts: `FULL_MVP_ISOLATED_PREP_2026-11-23.md`.

### Second authorized session — admission blocker

Same-guest acceptance was reauthorized for frozen `86f642e` with preserved database.
Read-only guest checks support independent clean-install/no-prior-enrollment status
(prerequisite Docker remains). **No new job/token/launcher or privilege grant** was
created. Frozen ownership guard rejects the same hostname: old admitted job
`fe14c634-b415-41a9-8ebe-eb9b416308f5` retains HELD generation-1 reservation;
`check_onboarding_ownership` raises `a provisioning job owns this hostname`.
The product retry path cannot release admitted/reconciliation-required failures.
No database/hostname workaround performed. Root CA helper/actual-path TLS/hash and
downstream gates were not executed in this second session. VM stopped/media empty;
no new acceptance services/access created. Details:
`FULL_MVP_FRESH_RC_SECOND_ACCEPTANCE_2026-11-23.md`.
For retry on this preserved environment, the prerequisite is a supported auditable
reconciliation/release path, not blind dispatch/rearm. Independent new-guest
acceptance is a separate approval route described above. Any product fix requires
a new candidate approval.

### Authorized fresh acceptance outcome — 2026-11-23

Operator approved local acceptance of
`86f642e8e5b1151055b7d50578ec553fbbc3c03a`, including image/executor/proxy sign-off.
**Zero-Touch FAIL**: fresh job `fe14c634-b415-41a9-8ebe-eb9b416308f5`,
installer/transport exit 2, no enrollment. Target policy used operator-owned CA
path; frozen installer correctly rejects non-root-controlled trust paths. Seven
wrapper phases reached INSTALLER_STARTED; job remains VERIFYING with
RECONCILIATION_REQUIRED. Failed evidence is retained; no replay/rearm performed.

| Fresh gate | Outcome |
| --- | --- |
| Approved frozen source/artifact and guest identity | PASS recheck; 11 packaged source files, guest TLS health/hash match |
| Operator image/executor/proxy sign-off | GRANTED for local session only |
| Prerequisites | Docker 29.1.3/Python venv installed on new guest |
| Zero-Touch / SUCCEEDED / enrollment / non-root telemetry | FAIL: CA path ownership preparation error, exit 2, no Host row |
| Real queue lifecycle / Engine isolation / inventory / HTTP probe | BLOCKED by failed enrollment; no executor created/container deployed |
| Agent/backend recovery / pending same-ID / journal redelivery | BLOCKED; not substituted with historical or mocked results |
| Backend–guest clock / real timestamp/probe dashboard | INCOMPLETE; preliminary Windows–guest samples not sufficient |
| TLS/proxy negatives | PARTIAL: untrusted CA and wrong SNI rejected, protected GETs 401 |
| Temporary sudo / executor access | Both sudo grants removed; launcher/control/arbitrary sudo denied; executor never created |
| Final cleanup | Prep unit explicitly disabled; token revoked, DB backup integrity OK; VM poweroff/media empty; backend/proxy/tunnel/relay stopped |

Evidence and cleanup record: `FULL_MVP_FRESH_RC_ACCEPTANCE_2026-11-23.md`.
The previous preparation table below predates this authorized failed attempt.
Next action requires a corrected **root-controlled CA policy and new explicit
action authorization**; never rearm this spent launcher or replay this job.
No push/merge/deploy. Synthetic demo remains available via
`FULL_MVP_LOCAL_DEMO_2026-11-23.md`; its existing 19/19 result is not fresh acceptance.

### Pinned fresh RC update — 2026-11-23

Policy commit `5dbc027087662d23e4dd0e4c31541cf27f34beb7`; artifact/pins commit
`915beb2bda9f0a191ffc5c6b16fa583314f31196`. Subsequent documentation-only freeze
does not change executable bytes; final SHA is reported in the approval packet.

| Gate | Verified result / remaining condition |
| --- | --- |
| Exact approved platform digest via normal product contract | PASS: 47 targeted regressions; mutable/malformed/other digest rejected; legacy lifecycle preserved |
| Full backend/agent/integration suite after artifact pin | PASS: 630 passed, 11 skipped, exit 0 |
| Frontend | PASS: 241 suite; after pin 23 relevant checks; final type/build exit 0 |
| Real browser synthetic demo on 915beb2 | PASS: 19/19, no page errors/non-GET provisioning; explicit UTF-8 foreground rerun |
| Artifact/source/pins | PASS: fullmvp3 SHA256 4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e; 11 source files matched Git |
| Independent guest / key login / bootstrap lock / detached media | PASS: new installed machine ID 17f1036a9b5c4dd6af727126b2ba0b21; console host key matched strict SSH; password L |
| Private-CA loopback transport | PASS preparation: Windows/WSL/guest health and guest proxied artifact hash; Caddy config validated |
| Fresh code review | No Critical/Important; 82 review checks passed |
| Zero-Touch / real Engine / recovery / clock / cleanup / sign-off | NOT RUN — awaiting consolidated approval |

See `FULL_MVP_FRESH_RC_AUTHORIZATION_2026-11-23.md` for exact identities,
ports/profile/budget/privileges/clock uncertainty and sign-off request; see
`FULL_MVP_LOCAL_DEMO_2026-11-23.md` for usable synthetic demo commands. The older
preparation blockers below are superseded by this update, not erased. Historical
runtime evidence remains bound to its original c894809 SHA. No privileged
NimbusOPS acceptance, push, merge or deploy has occurred in this continuation.

### New local candidate preparation (after historical checkpoint)

Historical evidence below remains bound to `c8948098825aced60f07db9be69ce1b6ed5e2950`
and is preserved verbatim in checkpoint commit `08b906d`. The subsequent local
frontend patch corrects UTC/age parsing and separates operation/container/last
HTTP probe wording. It does not supersede historical runtime evidence.

| Gate | New patch result | Tested scope |
| --- | --- | --- |
| Timestamp regression UTC / Asia/Jakarta | PASS: 8 / 8 | Local patched source, explicit offsets and equivalent ages |
| Applications targeted regressions | PASS: 37 | Local patched source; separate status meanings |
| Frontend suite / type check / build | PASS: 241 / exit 0 / exit 0 | Local patched source |
| Changed-view Chromium | PASS: 6 scenarios | Mocked API, UTC/Jakarta, desktop only |
| Fresh-context scoped code review | No Critical/Important | Frontend patch only |
| Independent guest | IN PROGRESS | New UUID/disk; installed identity/host key not yet verified |
| Immutable image enforcement | VERIFIED (code + tests) | All five catalog images are sha256 digest-pinned in `backend/app/services/deployments.py` (APPROVED_TEMPLATES/APPROVED_IMAGES) and mirrored in the agent allowlist `agent/nimbusops_agent/docker_exec.py` (APPROVED_IMAGES); exact-key digest matching rejects tags, other digests and aliases, guarded by `agent/tests/test_pinned_image_contract.py` (29 regressions, passing) and backend catalog pins in `backend/tests/test_deployments.py` |
| Fresh-host privileged gates / clock calibration / sign-off | NOT RUN | Separate authorization required |

The full local patch commit SHA is reported after committing; no new live runtime
SHA is claimed. See `FULL_MVP_CANDIDATE_PREPARATION_2026-11-23.md` for verification,
guest identity, registry digest, remaining blockers and incomplete authorization
packet. No push, merge, deploy or privileged acceptance in this batch.

This program implements and validates development changes; it does not convert
synthetic results into real-host acceptance. Integration branch was previously
pushed; no main merge or staging/production deployment occurred. Real installer
and Engine functional checks now exist on the authorized **reused** VM. Fresh-host
acceptance is still open. Current documentation edits remain local.

Actual tested software: `c8948098825aced60f07db9be69ce1b6ed5e2950`.
Continuation byte-compared 339 frozen runtime files with the matching Git archive
(0 differences). Historical and current VM UUIDs match: Ubuntu_Server is not an
independent guest. New state directories/database do not satisfy fresh-host proof.

## Repository reconciliation and baseline

Integration worktree: `C:/Users/user/.local/share/opencode/worktree/2bef8e/full-mvp-integration`.
Branch: `integration/full-mvp-rc`. Base: `7194f1009315249925d35c1738c05e1878e8e5f8`.
Fourteen worktrees were discovered. The dashboard branch contains the approved
finalization commits through7194f10; native worktree creation initially selected
main, then the new integration branch was explicitly created at7194f10.

| Source | Revision | Disposition |
| --- | --- | --- |
| main | adf459e9d851dfc7d6de0587d14f445524717919 | one missing ignore-rule commit integrated as307d9c2 |
| dashboard |7194f1009315249925d35c1738c05e1878e8e5f8| retained entire ancestry, no dashboard reimplementation |
| zero-touch hardening |41c9af144ad7cd1954f6bcf37dcad2f87dae5d2c| durable agent recovery/fail-closed Docker guards integrated as370826d; regression tests first in426664d |
| UTC normalization |c0255d4| implementation already present via b812976; not duplicated |
| real Docker branch |d571d69005760f3a8f91e1338d80406ee5425ec4| ancestor of dashboard baseline, not missing feature line |
| production Docker/private |98f15dd9f6a8aa9c8cd5f129e5f0bd451e4f30d3| divergent alternative packaging/deployment line; not blindly merged |
| monitoring private |e021a792b6f334bbbd2d4f45bac03683171252f7| ancestor of98f15dd, not a second missing chain |
| classroom intelligence |74a11a29d52166bee4622f939996ad7ef42d3fab| core cookie auth already shared; optional alerts/sparklines/Windows installer not imported into approved UI |

Production/private branches contain useful profile/installation machinery but a
competing agent installer contract. Their historical NO-GO reports are not live
acceptance evidence. Current candidate retains the reviewed dual-mode installer,
protected identity and custom verified CA path. Fresh deployment configuration
requires validation; a development branch is not a deployment recipe.

All original dirty/untracked files were left in their original worktrees, including
acceptance reports/harnesses in dual-mode-onboarding and multihost demo edits. They
were not staged/copied into this branch. The current tracked acceptance report is
older than the separate preserved outcome; it must not be mistaken for the latest
historical verdict.

## Historical Zero-Touch evidence — immutable

Candidate72a36e94b19fd39b555d7b2e477b325fe28de1c9; job
007ab9c1-9a05-4a43-9097-474b864e4d4b; acceptance FAIL, cleanup PASS, deployment NO-GO.
Persisted VERIFYING/INSTALL_ADMITTED, RECONCILIATION_REQUIRED, expired unconsumed
token, no installed agent/hosts/telemetry. Original dispatch discarded stdout and
stderr. Exact failure **UNKNOWN**, not proven to be SSH/sudo/token/systemd failure.
The newer local outcome report was read without opening its historical database,
remote host, root state or protected wrapper. No retry/rearm/snapshot restore.

## Milestone and evidence matrix

| Milestone | Development evidence | Mandatory remaining gate |
| --- | --- | --- |
| M0 | worktrees/ancestry reconciled, dedicated baseline, main hygiene + agent recovery integrated; baseline542 Python/226 frontend passed | no main merge/push requested |
| M1 | allowlisted bounded installer protocol, numeric exits, timeout/cancellation uncertainty, no redispatch regressions | new authorized real Ubuntu Zero-Touch; historical exact root cause unavailable |
| M2 | real local HTTP enrollment/telemetry; disposable status/replay/migration/backup tests | service identity/systemd/real-host telemetry/reconnect |
| M3 | Docker authorization/resource/isolation tests; real local HTTP pending-result recovery, synthetic executor | actual authorized Docker Engine lifecycle and inspect evidence |
| M4 | Chromium→Vite→FastAPI19/19; local HTTP interrupted result/ack recovery | integrated real-host onboarding+monitoring+Docker and service/network restart |
| M5 | immutable source-matched agent, local build/static/review and disposable backup validation | complete accepted real-host gates, validated target proxy/install config and release sign-off |

Evidence details: `FULL_MVP_ZERO_TOUCH_FINDINGS.md`,
`FULL_MVP_MONITORING_EVIDENCE.md`, `FULL_MVP_DOCKER_EVIDENCE.md`,
`FULL_MVP_SECURITY_GATES.md`. Operator startup/recovery and consolidated minimum
authorization: `../FULL_MVP_OPERATOR_RUNBOOK.md`.

## Agent distribution and recovery

Final immutable artifact:
`nimbusops-agent-1.0.0rc2-fullmvp2-ubuntu24.04-amd64.tar.gz`.
SHA256: `72e14b89a3c0dc407dc46398f8474dd38bd6e41cccdb6d06204df8a744554426`.
Backend/frontend pins agree; release regression compares every shipped source file.
`fullmvp1` was superseded after the final client acknowledgement fix; dualmode1/2
and fullmvp1 bytes are retained unchanged. The builder reuses existing wheel bytes
and installs nothing. This proves archive consistency, not fresh vulnerability
scans or Ubuntu execution.

Pending result journal recovers interrupted delivery and claim generations without
repeating recorded effects. Corruption/unreadability fails closed. Crash between
Docker execution and journal write remains uncertain; exactly-once is not claimed.
Installer phases become durable after transport returns/handled interruption;
SIGKILL can lose phase evidence, but admission still forbids redispatch.

## Verification ledger

- Baseline: `python -m pytest -q`:542 passed,11 skipped,3 dependency warnings.
- Baseline frontend: `npm test -- --run`:226 passed/32 files; router future warnings.
- Agent post-repair:146 passed,1 skipped; outcome journal9/9.
- Monitoring selection:186 passed,10 skipped (POSIX CA permission cases).
- Docker/local HTTP recovery selection:125 passed,3 dependency warnings.
- Final isolated browser harness: 19 passed, 0 failed; owned processes stopped,
  disposable DB removed. Artifacts: `C:/Users/user/AppData/Local/Temp/opencode/nimbusops-real-browser-_zjxaxyl`.
- Production `npm run build`: TypeScript/Vite PASS after final release-pin edits.
- Final frontend suite: `npm test -- --run` → 228 passed/32 files (React Router future warnings).
- Final `npx tsc --noEmit`: PASS.
- Scoped strict mypy worker/docker executor/rebuild helper PASS; scoped Ruff PASS on
  changed diagnostics/monitoring files. Pre-existing API/agent import-order,
  B008/RUF100 and phase-2 lint debt remains documented under P2.
- First clean full Python suite: `python -m pytest -q` → 600 passed, 11 skipped,
  3 dependency warnings, exit 0 in 135.14 s (includes real loopback agent/backend
  integration and the corrected diagnostics/regression tests).
- Final whole-branch review found no Critical defects and one Important durable-
  outcome bug: an HTTP 200 with `accepted=False` and a non-terminal status was
  treated as delivered. Fixed test-first in the Sender result acknowledgement
  path; terminal duplicate delivery remains safely acknowledged. The resulting
  source/archive mismatch forced a new immutable `fullmvp2` release with updated
  pins.
- Final full Python suite: `python -m pytest -q` → 603 passed, 11 skipped,
  3 dependency warnings, exit 0 in 140.15 s.

## Remaining blockers

### Real VM progress — 2026-11-23

Operator authorized reuse and administrative access to dedicated `Ubuntu_Server`.
Frozen candidate `c8948098825aced60f07db9be69ce1b6ed5e2950` was exercised against
new isolated state, preserving historical evidence. New Zero-Touch job
`e8b8795b-e7e7-4b64-8d1b-8fb51ed6d25a` SUCCEEDED with installer/transport exit 0
and fresh real telemetry. Unprivileged systemd identity, service restart, bounded
network interruption/reconnection and temporary sudo revocation were verified.
Real Engine executor lifecycle/limits/ownership checks passed; integrated HTTPS
agent queue DEPLOY and process-restart pending-result delivery were exercised.
Initial queue deployment HTTP probe was false; later independent probe returned
200. Owned containers removed and temporary Docker privileges revoked.

This supersedes earlier statements of no live installer/Engine execution and no
authorization, not the release verdict. See `FULL_MVP_VM_ACCEPTANCE_2026-11-23.md`
for precise scope, harness adaptations, results and remaining acceptance gaps.
Continuation closed functional backend restart/pending-operation recovery, queued
DEPLOY/STOP/START/RESTART with Engine/events/inventory/UI correlation, and real
interrupted result transport followed by claim-generation 1→2→3 redelivery.
Redelivered operation `b7b41554-2bef-48a0-935b-4fbe69c1b1a1` synchronized SUCCEEDED
with exactly one executor invocation and an empty journal. POSIX selection 30 passed.
New owned container removed, temporary Docker access revoked, test rules absent,
claim timeout restored to 600. Detailed evidence and timing are in the VM ledger
and `FULL_MVP_VM_CONTINUATION_EVIDENCE_2026-11-23.json`.
Fresh-host gate and final release sign-off remain open. Dashboard reported UTC
timestamps show a seven-hour discrepancy; no product patch has been made. Verdict
stays BLOCKED, with functional real-VM evidence rather than fresh-host acceptance.
Final independent evidence review supports the three functional scenarios, no
Critical findings, but retains Important fresh-host, dashboard UTC parsing and
uncalibrated cross-host clock findings. Timestamp values are source-specific;
exact cross-host timing is not proven. Sanitized JSON has no observed credentials.

### P0 release gates
- Fresh-host acceptance remains open: successful authorized Zero-Touch/service/
  telemetry/Engine results are functional evidence on the reused historical guest.
- Continuation's three functional scenarios passed; this does not waive fresh-host
  acceptance or the dashboard timestamp review finding.
- Calibrate backend/guest clocks for exact cross-host chronology; current evidence
  supports state/event correlation, not precise inter-host latency claims.

### P1 before staging acceptance/sign-off
- Final independent review and full local regression closure are recorded; real-host evidence below is still mandatory.
- Validate exact proxy TLS/certificate strategy and least-privilege executor
  profile on the fresh target; canonical Zero-Touch installer is telemetry-only.
- Run POSIX-only permission gates and privileged service lifecycle on new guest.
- Freeze SHA, approve one independent action identity, validate safe log capture,
  backup/restore, cleanup and rollback on fresh state.

### P2 limitations
- Repository-wide strict mypy debt predates this program; scoped checks do not
  establish a globally clean typing gate.
- Optional Sprint4B alerts/sparklines/Windows task installer/private deployment
  profile branch reconciliation is not included by implication in Full MVP.
- Existing browser scope does not prove real provisioning, real Docker, assistive
  technology certification or elapsed session TTL.

## Recommended release action

Keep current evidence edits local pending completion/review. Preserve tested SHA
and record any replacement candidate explicitly. Complete fresh-host and other
mandatory gates before FULL_MVP_RC_READY; staging deployment remains a separate
approval. Do not reinterpret VM reuse authorization as fresh-host independence.
