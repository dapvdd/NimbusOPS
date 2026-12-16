# Isolated boot/clock follow-up — 2026-11-24

Release **BLOCKED**; runtime candidate `86f642e8e5b1151055b7d50578ec553fbbc3c03a`.

User explicitly confirmed the identity addendum and authorized <=45 minutes of
preparation on VM `4daca95f-227c-4900-9ab0-816ae0b86ec6`, disk
`a3313c03-ae5f-4563-a837-0ebdddc93cd1`, machine ID
`61785f842e364f7da14ddc4c09347276`. Preparation clock starts
2026-11-24 13:37:03 +07:00; deadline 14:22:03 +07:00. Reserve time for cleanup.

Conditional authorization permits one <=90-minute acceptance only after actual
boot/clock impact and all current pre-admission gates pass, with >=20 minutes
cleanup and side effects stopped by minute 70. Identity confirmation is now
received; packet permits conditional authorization, not bypass of any gate.
Historical INSTALL_ADMITTED remains open regardless of isolated results.
No reinstall/new VM/host Hyper-V changes/cloud spend/push/merge/external deploy.

## Checklist

- [x] Read current packet/runbook and record authorization/deadline.
- [x] Start normal boot; inspect hang/service/clock behavior.
- [x] Establish new session key and strict identity binding.
- [x] Gather >=20 backend-bracketed clock samples, uncertainty and sync evidence.
- [x] Judge actual boot/clock impact; preflight not eligible for admission.
- [x] Stop before jobs/tokens/launcher because required gates remain unmet.
- [x] Preserve results, revoke access/prove denial, verify clean shutdown.

## Observations

Initial normal boot reached tty1 login. Subsequent normal boots displayed
clocksource long-readout warnings and, on one captured boot, a `raid6_choose_gen`
call trace plus implausible benchmark rates. Boot progress was delayed; SSH was
unavailable during part of this interval. Later login appeared, so this does not
prove a permanent hang. ACPI shutdowns have reached poweroff on several boots.

Operator access is still blocked: prior key remains revoked, new key generated
controller-side but not installed. Console account is locked. Attempts to capture
the short GRUB window for one-boot credential preparation have not yet succeeded.
One overly early Escape sequence caused BIOS `FATAL: Keyboard error:995`; reset
was performed at that pre-OS screen (not a guest filesystem reset). This is a
controller-input artifact, not evidence of a Linux failure. No persistent boot
configuration or host hypervisor settings changed.

Fresh read-only isolated DB counts remain zero for hosts/bootstrap_tokens/
provisioning_jobs/provisioning_ownership/operators. No job, token or launcher
created. No live clock calibration or preflight verdict is inferred from NTP or
prior session evidence.

## Diagnostic binding and calibration (not normal-boot acceptance)

One-boot rescue access installed only new public key `isolated-followup-20261124`.
Strict BatchMode/IdentitiesOnly/pinned known_hosts SSH subsequently matched console
machine-ID bytes and boot `99d0d7e9-d4fd-4f08-86f0-869395fadff8`. Rescue transitioned
to multi-user: system state running, 0 failed units, clocksource tsc, NTP active
but unsynchronized, NIC2 down/no default route. No sudo/executor permission granted.

Controller isolated backend/proxy started with explicit independent DB/pepper and
enrollment disabled; HTTPS health returned frozen build and database ok. Current
source compared against immutable LF archive: all 350 files identical, archive
SHA256 `d16f78aa378c5dece9adf913db79c597aa8fa18ca5ae50cdee5e51ba088201ac`.

20 SSH guest UTC samples bracketed by wall/monotonic clocks on WSL Ubuntu-24.04,
the same machine/clock namespace as the actual isolated backend. Minimum RTT
0.543060674 s; best offset guest minus backend **-156.337483776 s**, uncertainty
**0.271533750 s**, including RTT/2 + 2 microseconds resolution allowance + measured
wall/monotonic discrepancy. Offset range -156.342280192 to -156.145749504 s;
spread 0.196530688 s; maximum controller wall/monotonic discrepancy 2400 ns.
No demonstrated clock jump during this approximately 11.8-second sample window;
this does not establish stability across boot/restart. Raw samples retained in
`evidence/followup-20261124/clock-rescue-multiuser.json`. This is real diagnostic
backend-host calibration, not Windows sampling and not a normal-boot gate PASS.

No numeric offset threshold is specified by the packet; therefore the large
offset alone is not invented as a threshold failure. The packet requires bounded
uncertainty and repeat samples after restart/end. Normal-boot availability,
repeatability and live guest TLS preflight remain unproved. Do not admit on the
strength of rescue-only measurements or benign NTP state.

### Subsequent normal boot — available, but clock discontinuity observed

Normal boot `5a3595f9-4a79-4512-9ce9-ab9ae479db52`, cmdline without rescue argument,
reached running, 0 failed units, same machine identity and tsc source. No permanent
hang or current failed unit established. NTP active/unsynchronized; NIC2 down.
Journal explicitly reports `Realtime clock jumped backwards relative to last
journal entry, rotating.` This proves a journal-observed wall-clock discontinuity,
not its magnitude/cause or a specific in-boot jump during the sample interval.

20 additional normal-boot samples: best guest-minus-backend offset
**-70.246455552 s +/-0.269014762 s**, minimum RTT 0.538023309 s,
offset spread 0.271606784 s. The changed interboot calibration is not a stable
shared offset. Raw `clock-normal-end.json` and normal-boot observation retained.
No exact cross-host chronology claim is made. Root cause remains unproved.

**Admission held:** normal boot eventually works, but clock continuity across
restart has contrary journal evidence and has not been established safe for the
packet's timestamp/recovery gates. No actual guest TLS/artifact preflight PASS,
operator/target admission, job, token or launcher. Acceptance clock never started.
Remaining preparation time reserved for key revocation/evidence/clean shutdown.

## Cleanup and final gate ledger

Guest clean `systemctl poweroff` reached **poweroff at 14:14:59 +07:00**, within
the preparation deadline 14:22:03. Same VM/disk UUIDs verified, optical media none;
not savestate or forced poweroff. No reinstall/new VM/global Hyper-V/Windows or
persistent GRUB/kernel/source changes. One early BIOS keyboard-error reset is
separately disclosed above. No acceptance-side operations were attempted.

- Removed only this session's public key; authorized_keys verified 0 bytes.
  Fresh strict-key SSH returned `Permission denied (publickey)` while sshd was
  listening. Password/root SSH remain disabled. SSH service/socket stopped after
  denial; denial journal retained root-only.
- Docker service/socket/containerd independently inactive. No executor/sudo grant
  added; sudoers.d only README. No container created by this session.
- NIC2 down, no default route, host-only identity unchanged; no temporary NAT
  profile/rules introduced this session. Prior pinned image/CA/helper retained.
- Owned operator-home diagnostic files archived under `/root/rc-followup-evidence`
  then exact working copies removed. Session private key stays protected on
  controller, revoked on guest; old key remains revoked. No secrets in Git.
- Only identified owned backend/proxy/tunnel processes stopped; final PID checks
  absent and ports 22443/22444 not listening. Backend had enrollment disabled and
  no provisioning worker was started.
- Online backup integrity ok, foreign_key_check empty; hosts/bootstrap_tokens/
  provisioning_jobs/provisioning_ownership/operators all 0. Historical environment
  untouched; no restore/replay/rearm/reconciliation of historical job.

| Gate | Outcome |
|---|---|
| Addendum confirmation and conditional authorization | RECEIVED; no additional identity confirmation required |
| Same guest/disk/frozen source | PASS; 350 source files match |
| New scoped key / pinned SSH / machine binding | PASS, subsequently revoked |
| Normal boot availability | Reached running/0 failed units, intermittent delays; no permanent hang proved |
| Warning harmlessness / stable clock across restart | NOT ESTABLISHED; journal discontinuity observed |
| Backend-host bracketed samples | 20 rescue/multi-user +20 normal, uncertainty retained; diagnostic PASS, not overall clock PASS |
| Current controller HTTPS health/build | PASS |
| Current guest TLS/helper/artifact negatives and reservation/operator-target preflight | NOT COMPLETED; no admission |
| Exact-pin image pull | Prior verified evidence retained, no substitution/profile change |
| Zero-Touch, Engine lifecycle, recovery/redelivery, real dashboard | NOT RUN |
| Session-key denial, controller cleanup, clean shutdown | PASS |
| Historical INSTALL_ADMITTED disposition / release | OPEN / BLOCKED |

Protected evidence:
`/home/david/nimbusops-isolated-rc-20261123/evidence/followup-20261124/`:
53 files hashed and reverified in `sha256.json`, including raw clocks, console
screenshots, normal/rescue observations, key denial and final online DB backup.
Kernel journal retrieved as previous-boot evidence must not be substituted for
console trace screenshots from a different boot.

Verification: `git diff --check` clean; focused TLS/rebuild release tests **2 passed**
with one existing Starlette/AnyIO deprecation warning. Documentation only; runtime
SHA unchanged. Zero cloud spend, no push/merge/external deployment. Next work
requires a new bounded preparation authorization, explicit investigation of
clock discontinuity/boot delay, new session access, and all live gates; historical
release-owner disposition remains separate. No acceptance session was consumed.
