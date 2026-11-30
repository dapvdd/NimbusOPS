# Bounded local diagnostic — 2026-11-24

Baseline: documentation `c7a5d33`; frozen runtime unchanged at
`86f642e8e5b1151055b7d50578ec553fbbc3c03a`. User authorized at most 30 minutes,
same isolated VM/disk, guest-only evidence-backed reversible repair; no reinstall,
additional VM, or global Windows/Hyper-V change.

Session starts 14:27:56 +07:00; hard end 14:57:56, target cleanup by 14:50.
No acceptance authorized by diagnostics alone: all live gates and applicable
separate acceptance authorization required. Historical environment protected.

## Checklist
- [x] Read debugging playbook and prior acceptance contract; baseline HEAD clean.
- [x] Preserve pre-start VM config and four existing VirtualBox logs.
- [x] Establish new scoped credential and strict console/SSH identity binding.
- [x] Compare host/guest clock, sync, clocksource and normal-boot samples.
- [x] Repeat normal boot measurements; test only evidence-supported hypothesis.
- [x] Evaluate runbook, preserve final evidence, revoke access and shut down.

Initial state: same VM `4daca95f-227c-4900-9ab0-816ae0b86ec6`, disk
`a3313c03-ae5f-4563-a837-0ebdddc93cd1`, poweroff, optical media none.
RTC UTC, offset 0, effective paravirtualization kvm. Existing logs explicitly
record VT-x unavailable and NEM fallback; this is not by itself root-cause proof.

## Interim observations

New `diag30_ed25519` credential installed through one-boot rescue; console machine
ID bytes and SSH ED25519 fingerprint match approved identity; normal SSH uses strict
known_hosts, IdentitiesOnly and BatchMode. No sudo/executor grant.

Normal A (`1388d1d8-52c1-4b82-9eb1-729e337e8818`), following guest reboot inside
the same VBox process: running, 0 failed units, tsc selected after kvm-clock,
NTP active/unsynchronized, packet count 0, NIC2 down/no default route, no VBoxService
process observed. 20 backend-host-bracketed samples: best offset -100.469920256 s
+/-0.262149449 s, spread 0.468727296 s. VBox process reports 64.559972361 s
catch-up abandoned plus 33.649970427 s on guest reset, total 98.209942788 s.
Journald reports backwards relative to prior stored entry before timesyncd starts;
not proof of an NTP-induced or specific in-boot wall step.

Normal B (`2b5f58eb-dcef-4010-80ad-68c332b5e957`), cold start after clean S5
poweroff 14:34:36: running, 0 failed units, same tsc/sync/network state. 20 samples
best -1.085068288 +/-0.272961724 s; spread 0.888519936 s. A second 20-sample set
same boot: -1.691623680 +/-0.261341212 s; spread 0.669793280 s. No catch-up
abandonment in captured B log at first capture, and no backwards journal message
in initial B observation. Watchdog long-readout warnings remain. No numeric offset
threshold invented; a single improved cold boot is not repeatability proof.

Hypothesis: accumulated VBox virtual-time catch-up debt survives guest reboot
within the process and contributes to stale virtual RTC/wall initialization;
clean poweroff/new process removes this accumulated debt. A/B support correlation,
but boot path and host scheduling also differ; no sole causal attribution yet.
NEM/NativeApi plus rejected RealTSCOffset are confirmed environment facts, not a
proven defective component. No guest fix is justified from this comparison alone.

## Repeated comparison and causal limits

Normal C (`d3649ba2-6b2f-4335-a4ca-26272f7c4294`) followed a controlled Ctrl-Alt-Del
normal guest reboot from B. VBox logs ACPI reset and 39.373957925 s catch-up lag
abandoned at reset. Kernel RTC sets 07:36:46 UTC; journald detects backwards
relative to stored entry; timesyncd explicitly restores saved timestamp 07:37:08.
This is a **confirmed guest-side startup wall-clock adjustment mechanism**, not an
NTP packet or proof that timesyncd caused the preceding virtual RTC lag. Disabling
that safety mechanism/deleting its clock file would mask evidence, not repair RTC.
20 samples best -33.158497280 +/-0.253260724 s; repeated 20 best
-32.869024256 +/-0.268591107 s. Both running/0 failed units, tsc, NTP packets 0.

Normal D (`aaef3b8f-cfbf-4bc7-b356-68df6edab7f7`) followed another clean poweroff
and fresh VBox process. 20 samples best -0.789296384 +/-0.301735796 s, spread
3.054202112 s; final 20 best -1.438231552 +/-0.262789370 s, spread 0.571408384 s.
Running/0 failed units, same tsc, NTP packets 0; no backwards/saved-time restore
in captured D startup. Watchdog long-readout warning remains. Total **140 raw
samples on four normal boot IDs**, seven sets of 20; all original JSON retained.

Independent Windows-wall/monotonic brackets around 20 WSL clock reads show best
WSL-minus-Windows +0.781176832 +/-0.093931950 s. This is supplemental correlation
only; Windows does not substitute for backend-host/guest samples. Backend itself
was not started this session: samples use its actual WSL host clock namespace.

**Supported conclusion:** large warm-reboot skew recurs in the same VBox process
with abandoned virtual-time catch-up debt; two clean cold starts remove most of
that skew, without source/kernel/clocksource changes. Boot C has explicit saved-
timestamp restoration, explaining a startup discontinuity mechanism. These data
do not uniquely establish why virtual-time debt develops (host scheduling, NEM/
timer implementation, load, and RTC behavior are not isolated). No permanent hang
or failed system unit observed in the four normal boots. Short samples do not
prove sustained clock stability. Do not claim NEM alone is the root cause.

**Controller-clock confounder:** raw wall-minus-monotonic duration discrepancy
inside individual WSL brackets reaches 0.903583251 s in initial B and 0.869332131 s
in initial D. Per-sample uncertainty includes this measured discrepancy, not just
RTT/2; therefore best-RTT uncertainty is not a bound on a whole set's stability.
Other sets' maximum bracket discrepancies are <=3327 ns. Guest consecutive
wall-minus-monotonic increments differ by <=4896 ns during all sample windows;
this does not prove no pre-sample/startup step. Controller drift/steps outside
brackets also are not bounded by these checks. Full magnitude attribution to
guest/VirtualBox is unjustified. Raw `sample-continuity.json` retains these checks.

## Runbook ruling and next environment

No invented numeric skew threshold. Acceptance contract step 7 requires actual
backend-bracketed uncertainty/sync evidence repeated after restart/end; recovery
and dashboard require defensible timestamps. Sampling is now repeatable as a
procedure, but the **clock behavior is not stable across normal guest reboot**.
Cold-start improvement alone cannot qualify the required controlled restarts.
Warning harmlessness remains unproved. No eligible complete preflight or admission;
no job/token/launcher/worker, enrollment or Docker queue action. Acceptance not
started and no new acceptance authorization inferred from diagnostic approval.

No guest repair applied: manual clock set, forcing another clocksource, removing
timesync state, or adding network/time software is not an evidence-backed repair
of the observed virtual-time debt. No package installation/network change, no
global Windows/Hyper-V/VM config change, no reinstall/additional VM.

**One concrete recommendation for the next test environment:** separately authorize
a dedicated Ubuntu 24.04 amd64 acceptance environment on a Linux host with native
KVM (not VirtualBox NEM), with an explicitly permitted reachable time source; retain
this VM/disk/evidence unchanged. Use a backend controller with separately verified
wall/monotonic continuity as well. Before provisioning admission, repeat the same
20-sample backend brackets on cold boot, normal reboot, and end, plus raw timer/
sync evidence. This changes the problematic virtualization/time path rather than
masking skew. It is a recommendation only, not executed or authorized here.

## Cleanup and verification

Diagnostic effects stopped early; guest clean `systemctl poweroff` reached S5/
`VMState="poweroff"` **14:45:41 +07:00**, same VM/disk UUIDs, optical none. One-
boot rescue edits only, no saved GRUB/kernel change. New public key removed by
exact key match; authorized_keys 0 bytes. Strict fresh SSH denied `Permission
denied (publickey)` while console proved sshd listening. SSH stopped afterward;
denial journal and final boot journal retained under `/root/rc-diag30-evidence/`.
Docker/service socket/containerd all inactive; sudoers.d only README. No new sudo
grant, executor/group change, container, network rule/profile or default route;
NIC2 down, host-only unchanged. Prior public CA/helper and image cache retained.

Controller backend/proxy/worker/forward were never started this session; final
22443/22444 closed and previous owned PIDs absent. Online independent DB backup:
integrity ok, foreign_key_check empty; hosts/bootstrap_tokens/provisioning_jobs/
provisioning_ownership/operators all zero. Historical environment untouched, no
restore/replay/rearm. Protected evidence directory:
`/home/david/nimbusops-isolated-rc-20261123/evidence/diag30-20261124/` contains
**57 hashed and reverified files** in `sha256.json`, including 140 raw clock
samples, continuity checks, VBox logs before rotation, console screenshots,
guest observations, denial and final backup. Session credential stays protected
outside Git and revoked on guest. No secrets committed.

Focused verification: TLS/rebuild release tests **2 passed, 1 existing
Starlette/AnyIO deprecation warning**; diff check clean. Runtime not modified.
Release remains **BLOCKED**, including separate historical INSTALL_ADMITTED
disposition. Diagnostic approval is closed, not silently extended.
