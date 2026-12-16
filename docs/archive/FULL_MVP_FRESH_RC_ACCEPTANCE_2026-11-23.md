# Fresh local acceptance — approved 86f642e

Operator explicitly approved SHA `86f642e8e5b1151055b7d50578ec553fbbc3c03a`
and authorization packet, image/executor/proxy sign-off, one verified guest,
90 minutes, zero cloud spend. No push/merge/deploy authority.

Session started approximately 2026-11-23 06:36 UTC; stop effects by 07:46 UTC,
reserve through 08:06 UTC for cleanup/report (90-minute maximum).

## Checklist
- [x] Clean branch; frozen archive source/hash and guest CA-valid endpoints rechecked.
- [x] Fresh job/operator/token and narrow one-use launcher.
- [ ] Zero-Touch installer exit, SUCCEEDED/enrollment/non-root/telemetry.
- [ ] Clock samples/uncertainty and restart/outage/backend recovery.
- [ ] Queue pinned lifecycle/Engine/isolation/inventory/probe and real dashboard.
- [ ] Bounded journal/redelivery one RESULT/single invocation.
- [ ] TLS/proxy negatives, temporary privilege revocation, owned cleanup.
- [x] Final evidence/status; documentation-only commit follows verification.

## Failed gate (preserved, no replay)

New job `fe14c634-b415-41a9-8ebe-eb9b416308f5` admitted once. Seven wrapper phases
through INSTALLER_STARTED recorded; numeric installer **2**, transport **2**;
state VERIFYING with RECONCILIATION_REQUIRED, no Host row/enrollment. No retry,
launcher rearm, token reuse or state deletion. Gate is **FAIL**, not a transport
success or SUCCEEDED claim.

Confirmed setup error: policy CA path `/home/rcoperator/acceptance-ca.pem` is owned
by rcoperator; `prepare-ca.py` requires root-owned file and all ancestor directories.
Read-only reproduction of frozen helper against this path returns
`Invalid CA configuration: ValueError`, exit 2. `/opt/nimbusops-agent` and enrolled
identity remain absent. Thus installer fails at CA validation before package/user/
identity setup. Preparation transport success did not prove installation trust
ownership suitability. Correct future profile must stage CA under a root-controlled
path and use a newly authorized action; this failed action is never rearmed.

Prerequisite Docker/Python venv installation completed on new guest (Docker package
29.1.3); no executor user was created, no Docker group access granted, no container
deployed. All dependent lifecycle/recovery/redelivery/real UI gates **BLOCKED**.

TLS negatives: untrusted CA rejected; wrong SNI rejected with TLS internal alert
(not claimed as client hostname-check evidence); protected hosts/jobs GET returned
401 unauthenticated. 20 preliminary guest-vs-Windows UTC samples retained externally;
minimum-uncertainty sample offset +2.022059014 s ±7.088150 ms. These are **not** the
required backend–guest calibration, so clock gate remains incomplete.

Cleanup fixed control removed both sudo grants; full visudo passed, launcher,
control and arbitrary sudo denied afterward. No executor account exists. Initial
combined disable command encountered absent agent unit and left preparation unit
enabled; console cleanup explicitly removes that unit enablement before final boot.
Console then printed **SPENT_RETAINED / PREP_DISABLED / PRIVILEGES_REVOKED**;
screenshot `nimbusops-fresh-rc/cleanup-console.png` retained externally. No firewall
rules or outages were introduced; reverse tunnel ended with guest shutdown, WSL
SSH byte relay stopped, backend stopped and start configuration restored to
enrollment disabled. Dedicated CA was never installed in global trust stores.
Fresh bootstrap token explicitly revoked with record retained. SQLite online backup
saved outside Git under WSL `evidence/failed-acceptance.sqlite3`, integrity_check OK.
Clean rescue shutdown remained running/blank after unmount/sync and poweroff
requests; VirtualBox poweroff used only after sync to finish that live session,
not snapshot rollback or installed-state reset. Final installed boot follows.
Final installed boot confirmed sudo denial, absent executor/agent identity and no
reverse-forward listeners. It also showed preparation unit still **enabled**:
earlier console absence test was not sufficient proof of successful unit cleanup.
This is retained as a cleanup failure pending corrective offline disable.
Corrective console action `systemctl --root=/mnt disable nimbusops-fresh-prep.service`
printed the exact removed enablement symlink; separate `is-enabled` returned
**disabled**, screenshot `cleanup-disabled-final.png`. Earlier multi-line keyboard
input was interleaved/lost while console startup messages ran; separate commands
with explicit output established cleanup. Caddy stopped; only historical port
20443 was left untouched. Final guest is shut down after sync/unmount; no acceptance
backend, proxy, relay or reverse tunnel remains. Session ended about 07:00 UTC,
well within 90 minutes; zero cloud spend. No code/artifact changes were made.
VirtualBox final check: **poweroff**, optical drive **emptydrive**. WSL no listeners
at 21443/21444/22243; unrelated historical 20443 preserved. Release consistency
tests rerun: **2 passed**; Git diff whitespace check passed. Remaining unchecked
acceptance gates are failures/blocked, not unrecorded successful work.

## Evidence
Preflight packaged source: 11 files match approved Git; fullmvp3 artifact SHA256
`4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e`.
Guest verified-CA backend/proxy health both report approved SHA; proxied download
hash matches pin. Guest operator password remains locked. These are pre-dispatch
observations, superseded by the failed attempt recorded above.

Ruling: use existing execution ledger and external acceptance scripts, not new
implementation tasks/worktrees — frozen code is under test, not being modified.

Prepared launcher payload SHA256
`35509aadae5da11edc21c77aadb94b2290adbeb155504802fe619b4b3ba2893c`.
The harness captures frozen product-generated script, checks byte equality before
dispatch, substitutes only the fixed sudo launcher; token/stdin and worker admission
remain product code. Launcher checks guest machine ID/hash/zero args and atomically
creates spent marker. Sudo permits launcher and fixed identity checks only.
Separate fixed-command root control permits status/restart/executor/cleanup only;
no arbitrary command or input. Both grants must be removed and denial verified.
Clean ISO rescue prepares these root-owned files on the verified new disk. Console
rescue host hash checked by explicit equality (MATCH_VERIFIED), distinct from the
installed host key. VirtualBox console screenshots require Windows OCR in this
session (image reader unavailable); preserved screenshots and OCR equality result.
WSL loopback cannot reach Windows SSH port directly; byte relay WSL localhost:22243
to Windows localhost:22243 preserves end-to-end strict SSH host verification.
