# Isolated identity addendum — preparation/cleanup continuation

Runtime remains frozen at `86f642e8e5b1151055b7d50578ec553fbbc3c03a`.
Release and admission remain **BLOCKED**. This is not acceptance authorization.

## Session authorization and checklist

User authorized one new session, preparation/cleanup only, at most 45 minutes on
the existing VM/disk; no reinstall, cloud spend, admission, job, token or launcher.
Start: 2026-11-24 12:50:11 +07:00. Deadline: 13:35:11 +07:00.
Begin cleanup no later than 13:20:11 +07:00. Preserve historical evidence.

- [x] Resume preserved state and recover console without discarding saved state.
- [x] Compare console and SSH machine ID byte-for-byte on the same boot; record
  boot ID, VM/disk UUID, hostname, IP and SSH fingerprint.
- [x] Inspect normal-boot and clock evidence; distinguish observation from cause.
- [x] Verify pinned linux/amd64 image path under intended acceptance profile;
  distinguish registry/content checks from Docker Engine pull.
- [x] Revoke previous temporary key and prove denial; reconcile owned temporary
  files/processes/network and perform clean shutdown.
- [x] Preserve evidence, update status, verify and commit local documentation.

## Results

### Identity binding verified on resumed boot

| Field | Observed value |
|---|---|
| VM name | `NimbusOPS-Isolated-RC-20261123` |
| VM UUID | `4daca95f-227c-4900-9ab0-816ae0b86ec6` |
| Disk UUID | `a3313c03-ae5f-4563-a837-0ebdddc93cd1` |
| Machine ID | `61785f842e364f7da14ddc4c09347276` |
| Same console/SSH boot ID | `f04035c9-273e-45d4-aa64-71f040ce6a2b` |
| Hostname | `nimbusops-isolated-rc` |
| Host-only IP | `192.168.56.108/24` on `enp0s3` |
| Host-only MAC | `08002793763B` |
| Operator | `rcisolated`, UID 1000 |
| SSH ED25519 fingerprint | `SHA256:WORw5DO8tav95RLFrogjAgWlWAV6dVGyuvmfTxk7ftg` |
| Guest kernel | `6.8.0-139-generic` |

Direct console `cat` plus `od -An -tx1 /etc/machine-id` was captured in
`continuation-console-identity.png` outside Git. SSH with BatchMode,
IdentitiesOnly=yes, StrictHostKeyChecking=yes and the existing isolated known_hosts
read `/etc/machine-id` and compared its bytes to the console-generated transcript.
Assertion passed, including trailing LF; same boot-ID assertion passed. Hex bytes:
`36313738356638343265333634663764613134646463346330393334373237360a`.
The old `…03347276` value is an OCR transcription error, not a new guest identity.
Historical evidence is retained rather than overwritten.

### Boot and clock investigation

Saved state resumed without discard. Console rescue access worked; transitioning
to multi-user enabled strict SSH. Its saved clock was stale and NTP unsynchronized.
ACPI shutdown reached poweroff, followed by a normal boot (no rescue argument),
boot ID `71755255-5caa-44d8-9b29-d1a3346802f0`, kernel `6.8.0-139-generic`.
`systemctl is-system-running` returned `running`. Normal-boot journal still contained
`clocksource: Long readout interval, skipping watchdog check` (about 8 seconds).
NTP remained unsynchronized; no backend-bracketed acceptance calibration performed.

Subsequent one-boot rescue again showed kernel task traces in `raid6` initialization
and implausible benchmark values (e.g. 77028256 MB/s). Root cause is **not proven**.
Host log shows VT-x unavailable and fallback to NEM/Windows Hypervisor Platform;
this is a diagnostic lead, not a causal conclusion. No Hyper-V host configuration,
kernel package, persistent GRUB option or runtime source was changed.

### Image readiness — PASS for registry and Engine; executor not admitted

Guest NIC2 used the intended direct VirtualBox NAT path: `enp0s8`, DHCP
`10.0.3.15/24`, gateway `10.0.3.2`. Network profile was temporary under
`/run/systemd/network/10-rc-nat.network`; host-only identity/network stayed unchanged.
Rescue initially lacked D-Bus, so networkctl failed and DNS lookup failed; starting
the existing dbus service allowed DHCP and DNS normally. No registry mirror,
retag, custom CA bypass, substitute image or registry proxy was introduced.

From guest, standard verified HTTPS Docker Hub token/registry requests fetched:

- Exact manifest, 2495 bytes, SHA256
  `62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8`.
- Config blob, 10785 bytes, SHA256
  `6769dc3a703c719c1d2756bda113659be28ae16cf0da58dd5fd823d6b9a050ea`.
- Content SHA256 assertions passed; config OS/architecture asserted `linux/amd64`.

Docker Engine `29.1.3`, local default socket and linux/amd64 server, then completed:

```sh
docker pull --platform linux/amd64 nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8
```

All layers completed; command returned 0 and exact digest. Image inspect asserted
`Os=linux`, `Architecture=amd64`, and exact pinned RepoDigest. **Engine pull no
longer remains unproved for this preparation boot.** This was root console
preparation, not the future temporary executor identity. Executor permissions,
backend→agent pin propagation and lifecycle/ownership/resource/isolation checks
remain NOT RUN and require later acceptance. No executor group/sudo grant and no
container were created. Cache is retained as a pinned preparation prerequisite.

After NAT became usable, timedatectl reported synchronized=yes. This is not the
required backend-bracketed clock calibration and does not resolve boot anomalies.
Evidence outside Git: runtime `evidence/continuation-20261124/registry.txt` and
protected controller `continuation-image-results.txt`.

### Cleanup

Cleanup completed before session deadline; guest reached clean poweroff at
2026-11-24 13:13:25 +07:00 (about 23 minutes after session start).

- Removed only the previous temporary operator key from authorized_keys; file
  was 0 bytes afterward. Original public-key evidence retained root-only.
  While sshd was still listening on 22, fresh BatchMode/IdentitiesOnly/strict-host
  connection with that same key returned `Permission denied (publickey)`.
  Server journal showed the corresponding authenticating-user connection closed
  preauth. Password and root SSH login remained disabled.
- `docker ps -a --no-trunc` showed no containers. Docker service/socket and
  containerd were stopped and independently observed inactive. No executor or
  sudo grant was added; `/etc/sudoers.d` contained only README.
- Removed the owned runtime NAT profile, reloaded networkd, brought NIC2 down,
  reverted its DNS state and flushed its addresses. Final NIC2 DOWN, no default
  route; host-only `192.168.56.108/24` unchanged. VirtualBox host-only/NAT adapter
  settings unchanged. No firewall disruption or port-forward rule was introduced.
- Archived owned guest temporary helper/CA copies, probe scripts and result files
  into root-controlled evidence, then removed the working copies from operator
  home. Removed the final operator-home cleanup transcript after retrieval.
  Root-controlled CA/helper under `/etc/nimbusops-acceptance/isolated-rc` and
  pinned image cache remain deliberate preparation assets; root evidence and
  scripts remain preserved, not active grants/services. No private CA key on guest.
- Stopped SSH service/socket after denial proof, synced, issued guest
  `systemctl poweroff`. VirtualBox verified `VMState="poweroff"`, same VM/disk UUIDs,
  optical media `none`. This was not savestate or forced poweroff.
- Controller prior owned PIDs 399/400/712 absent; ports 22443/22444 not listening.
  Fresh online DB backup integrity `ok`; hosts/tokens/jobs/ownership/operators all
  zero. No historical DB/VM/job/launcher accessed or mutated.

Protected controller evidence directory:
`/home/david/nimbusops-isolated-rc-20261123/evidence/continuation-20261124/`.
It includes identity/boot screenshots, raw registry/image/cleanup/denial evidence,
`final-preparation-backup.sqlite3`, and `sha256.json` for 28 evidence files.
Guest root evidence: `/root/rc-continuation-evidence/`.

## Verdict and explicit confirmation boundary

| Gate | Result |
|---|---|
| Same-boot console/SSH byte identity and fingerprint | PASS |
| Normal boot | Reached running; clocksource warning persists |
| Boot/clock stability | BLOCKED: intermittent trace/implausible benchmark, cause unknown |
| Registry digest/config linux/amd64 | PASS |
| Guest Docker Engine exact-pin pull/inspect | PASS |
| Separate executor / backend→agent deployment | NOT RUN; admission prohibited |
| Previous key revocation and live authentication denial | PASS |
| Temporary processes/network cleanup and clean poweroff | PASS |
| New job/token/launcher | NONE; DB counts zero |
| Release | BLOCKED |

This is the complete observed identity addendum for user review, **not approval
to admit**. Await explicit confirmation. Even with identity confirmation, boot
stability remains a pre-admission blocker; do not infer permission for host
Hyper-V changes, persistent boot workarounds, a new runtime freeze or additional
repair time. Re-access requires an explicitly scoped temporary credential; the
old key is revoked. Live TLS/helper/artifact preflight, operator/target binding,
clock calibration and all acceptance gates must be rerun/proved as applicable
after authorized preparation. Historical `INSTALL_ADMITTED` release disposition
remains unresolved and separate. Zero cloud spend; no push/merge/deployment.

Documentation verification: `git diff --check` clean; focused release tests
`python -m pytest -q backend/tests/test_tls_release.py backend/tests/test_rebuild_release.py`
returned **2 passed**, one existing Starlette/AnyIO deprecation warning. No runtime
code changes or refreeze. Operational work stopped at poweroff; evidence and
documentation closure completed within the same 45-minute authorization.
