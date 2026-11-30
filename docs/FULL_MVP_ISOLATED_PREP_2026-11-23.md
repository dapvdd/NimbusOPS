# Isolated acceptance preparation — partial, blocked before preflight

## Authorization and boundary

The isolated acceptance packet (`FULL_MVP_ISOLATED_ACCEPTANCE_APPROVAL_2026-11-23.md`)
was approved for **preparation only** on 2026-11-23. Acceptance, job/token/launcher
creation, push/merge/deploy and cloud spend remain unauthorized. Runtime stays
frozen at `86f642e8e5b1151055b7d50578ec553fbbc3c03a`; no product patch exists.

Preparation ran from ~19:51 to ~20:45 local time, inside the approved 90-minute
preparation cap. It was stopped before the cap expired because the preflight gate
could not be satisfied with the local guest-access configuration.

## What was actually created and verified

- New VM `NimbusOPS-Isolated-RC-20261123`, UUID
  `4daca95f-227c-4900-9ab0-816ae0b86ec6`, 2 vCPU / 3072 MiB, 25 GiB dynamic VDI
  UUID `a3313c03-ae5f-4563-a837-0ebdddc93cd1`, NIC1 MAC `08002793763B` on the
  loopback-only host network `192.168.56.0/24`, NIC2 NAT added during a repair
  attempt. No clone, snapshot or disk of the historical VM was used.
- Ubuntu 24.04.5 LTS amd64 installed from the local official ISO
  `ubuntu-24.04.5-live-server-amd64.iso` through VirtualBox 7.2.8
  `unattended install` (autoinstall), operator `rcisolated`, hostname
  `nimbusops-isolated-rc` observed at the console and in generated user-data.
- Guest observed on `192.168.56.108` (host neighbor MAC equals the new NIC MAC).
- Frozen artifact SHA256 `4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e`,
  frozen CA helper blob SHA256 `aeaa45c348ede5f587e047c93d31f46845571d6aaa560523c179156e973d34a6`,
  and pinned image digest `nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8`
  were re-verified before provisioning.
- Generated autoinstall password hash was independently matched to the intended
  operator password using SHA-512 crypt, so the value written to user-data is known.

## Blocker — preflight not reached

- The guest TCP/22 is not reachable from either the Windows host or WSL after two
  clean installs. The second install included a post-install command to install
  `openssh-server`, inject the operator public key and enable the service; the
  listener still did not appear.
- Console login as `rcisolated` was rejected even though the stored hash matches
  the typed password. The account state (possible lock or shadow prefix) has not
  been inspected because a stable root shell was not obtained. VirtualBox scancode
  console interaction and GRUB recovery attempts were unreliable within the cap.
- Therefore the following mandatory pre-admission gates are **NOT RUN** for the new
  guest: CA/public-certificate staging under root-controlled ancestors, execution
  of the frozen `deploy/prepare-ca.py` helper on the exact guest path, HTTPS health
  and artifact SHA256 proof through `https://localhost:22444` from the guest,
  target reservation check, backend/proxy configuration match, strict SSH
  fingerprint binding and machine-ID/IP/disk-UUID binding.
- No new backend, database, pepper, CA, job, bootstrap token, launcher, privilege
  grant, executor or container was created. No admission was attempted.

## Preservation and final state of this phase

- Historical VM `NimbusOPS-Fresh-RC-20261123` (`fa410fc2-0a17-4d14-9a75-656e8d2af0cf`)
  remains `poweroff` and untouched, as do its database, failed job
  `fe14c634-b415-41a9-8ebe-eb9b416308f5`, HELD generation-1 ownership, spent
  launcher and all prior evidence.
- The new VM is powered off with its disk preserved as partial preparation evidence.
  Its temporary credentials and screenshots stay outside Git in
  `C:/Users/user/AppData/Local/Temp/opencode/nimbusops-isolated-rc/`.
- Release remains `BLOCKED`. The historical `INSTALL_ADMITTED` reconciliation finding
  remains open and is not addressed by this partial preparation.

## Additional 30-minute preparation session (2026-11-24, 07:59–08:21 local)

A second, explicitly approved preparation session of at most 30 minutes was executed
on the same VM and the same preserved disk. No reinstall, clone, snapshot, new VM or
cloud spend occurred. The virtual DVD holding the installer ISO was detached only to
clear a `VERR_SHARING_VIOLATION` on boot; the VM then booted from the existing disk.

### Console access and guest identity

- A stable root shell was obtained through the official Ubuntu recovery path:
  GRUB → Advanced options → recovery mode → `root` → `Press Enter for maintenance`.
- `passwd -S rcisolated` returned `rcisolated P 2026-11-23 0 33333 7 -1`: an active
  password, not locked or expired. The earlier console rejection was an input-path
  problem, not a disabled account.
- `cat /etc/machine-id` → `61785f842e364f7da14ddc4c03347276`.
- `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` →
  `256 SHA256:WORw5DO8tav95RLFrogjAgWlWAV6dVGyuvmfTxk7ftg root@nimbusops-isolated-rc (ED25519)`.
  This value was returned as raw bytes from the guest, not read through screen OCR.
- Guest interface `enp0s3` holds `192.168.56.108/24`.

### sshd finding and why the Windows/WSL path was not tested

- `systemctl is-active ssh` → `inactive`; `test -x /usr/sbin/sshd` → `SSHD_MISSING`.
  There is no listener on TCP/22 inside the guest. Per the approved instruction, the
  Windows and WSL TCP path was therefore **not** re-tested.
- The autoinstall post-install command could not install `openssh-server`. In this
  session the NAT adapter `enp0s8` had no DHCP client (`dhclient` absent) and its
  gateway `10.0.2.2` did not answer; installing the package was not possible within
  the cap. Guest-to-host HTTP over host-only `192.168.56.1` did work (status 200).

### Preflight result — PASS (transport-only, no backend)

Files were fetched by the guest from a temporary host-only HTTP server and the results
were posted back as raw bytes, avoiding screen OCR.

- CA staged at `/etc/nimbusops-acceptance/isolated-rc/ca.pem`, directory `UID 0`,
  `MODE 0o755`, with the root-controlled ancestors required by the frozen helper.
- Frozen helper downloaded with SHA256 `bd9b599a27cd91000115efc4b04c30e1c38f1e52ed6461c0453167e7ddde1e97`
  (identical to the frozen runtime copy under WSL) and executed as
  `python3 prepare-ca.py /etc/nimbusops-acceptance/isolated-rc/ca.pem` → exit code `0`.
- Frozen artifact downloaded with SHA256
  `4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e`.
- A guest-local TLS endpoint on `https://localhost:22444`, using a certificate signed
  by the staged CA, returned `TLS_OK /api/v1/health 200` and
  `TLS_OK /releases/nimbusops-agent-1.0.0rc2-fullmvp3-ubuntu24.04-amd64.tar.gz 200`
  with the same frozen artifact SHA256 above. This is **transport preflight only**: it
  proves CA path validation, TLS trust and artifact integrity from inside the guest;
  it is not a live backend deployment or an acceptance gate.

### Boundaries honoured

- No job, bootstrap token, launcher, backend, database, CA for a backend, privilege
  grant, executor or container was created. No admission was attempted.
- The temporary host HTTP/POST servers were stopped; host ports 8000 and 8001 are free.
  The VM is powered off with the same disk UUID
  `a3313c03-ae5f-4563-a837-0ebdddc93cd1` preserved.
- Old VM, database, failed job `fe14c634-b415-41a9-8ebe-eb9b416308f5`, HELD
  generation-1 ownership, spent launcher and all historical evidence remain untouched.
- Release remains `BLOCKED`. The historical `INSTALL_ADMITTED` reconciliation finding
  is still open, and acceptance still requires a separate explicit approval.

## Remaining decision

Preparation preflight is now complete, but live acceptance is not authorized and no
acceptance gate has run. The open choices are to approve one bounded acceptance
session for this isolated guest (with sshd installation still to be solved), or to
abandon this guest and pursue the auditable reconciliation-fix route, which needs a
new frozen SHA and approval. Any acceptance must preserve the old evidence and keep
`BLOCKED` until all gates, cleanup and release review pass.
