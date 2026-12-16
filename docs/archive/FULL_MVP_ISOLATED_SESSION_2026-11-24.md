# Isolated local session — 2026-11-24

Candidate: `86f642e8e5b1151055b7d50578ec553fbbc3c03a`. Release: **BLOCKED**.

Follow-up: user authorized a new <=45-minute preparation/cleanup session starting
12:50:11 +07:00. Complete observed identity, image readiness and cleanup results
are in `FULL_MVP_ISOLATED_IDENTITY_ADDENDUM_2026-11-24.md`. Identity discrepancy
resolved as OCR error; exact-pin Engine pull passed; previous key revoked/denied;
guest cleanly powered off at 13:13:25. Boot instability remains unresolved.
The original interrupted-session ledger below is retained as historical evidence.

## Authorization and progress ledger

- User authorized additional preparation (maximum 90 minutes) and one conditional
  local acceptance (maximum 90 minutes; effects stop by minute 70 for >=20 minutes
  cleanup). Preparation began at 08:27 local; deadline 09:57 local. Acceptance
  clock has not started; admission remains held.
- Existing VM/disk only; no reinstall, additional VM, cloud spend, push, merge or
  external deployment. Preserve historical environment and evidence unchanged.
- [x] Recover console and install official SSH prerequisites.
- [ ] Strict-key login and complete identity binding/addendum.
- [ ] Isolated backend/DB/pepper, exact helper and live TLS/artifact preflight.
- [ ] Resolve identity approval boundary before job/token/launcher creation.
- [ ] One Zero-Touch job, lifecycle, recovery, clock/dashboard gates if admitted.
- [ ] Cleanup, evidence, gate verdict and local documentation commit.

## Provenance reconciliation

`git show 86f642e8e5b1151055b7d50578ec553fbbc3c03a:deploy/prepare-ca.py`
returns LF bytes with SHA256
`aeaa45c348ede5f587e047c93d31f46845571d6aaa560523c179156e973d34a6`.
Replacing LF with CRLF gives SHA256
`bd9b599a27cd91000115efc4b04c30e1c38f1e52ed6461c0453167e7ddde1e97`.
Thus the previous transport-only experiment used a CRLF checkout copy, not the
literal frozen blob. New live preflight must use the LF blob matching the packet.
Previous localhost-only evidence remains transport-only, not live acceptance.

## Observed results before server restart

- Official Ubuntu apt installation completed; `sshd` became present and listened
  on TCP/22. `systemd-networkd` DHCP restored NIC2 using `10.0.3.15/24`, gateway
  `10.0.3.2` (the previous assumed `10.0.2.2` was not this adapter's gateway).
- New operator key installed; password locked and SSH password/root login disabled.
  No passwordless sudo grant was added. Login from the isolated WSL runtime with
  BatchMode and StrictHostKeyChecking=yes succeeded after normal multi-user startup.
- VM UUID `4daca95f-227c-4900-9ab0-816ae0b86ec6`; disk UUID
  `a3313c03-ae5f-4563-a837-0ebdddc93cd1`; hostname `nimbusops-isolated-rc`;
  host-only IP `192.168.56.108`; operator `rcisolated`; ED25519 fingerprint
  `SHA256:WORw5DO8tav95RLFrogjAgWlWAV6dVGyuvmfTxk7ftg` matches console and actual SSH.
- **Identity discrepancy remains:** raw SSH reported machine ID
  `61785f842e364f7da14ddc4c09347276`, whereas prior console OCR was transcribed as
  `61785f842e364f7da14ddc4c03347276`. A new reliable console comparison was not
  completed. Do not silently adopt either as a confirmed console/connection binding.
- Independent runtime `/home/david/nimbusops-isolated-rc-20261123/` created with
  fresh DB, pepper and scoped private CA; no old DB/credentials imported.
  Frozen LF archive matched 350 runtime source files; archive SHA256
  `d16f78aa378c5dece9adf913db79c597aa8fa18ca5ae50cdee5e51ba088201ac`.
- Actual backend/proxy on controller loopback 22443/22444, exposed via strict SSH
  reverse forwards to guest loopback only, returned health build
  `86f642e8e5b1151055b7d50578ec553fbbc3c03a`. From guest the exact LF helper exited
  0 at `/etc/nimbusops-acceptance/isolated-rc/prepare-ca.py`; CA file and all ancestors
  were root-owned, non-symlink and not group/world writable. Artifact TLS download
  matched SHA256 `4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e`.
- Untrusted CA was rejected. Proxy wrong-SNI was rejected separately; explicit
  client hostname mismatch against the actual backend also raised
  `SSLCertVerificationError`. Raw evidence: runtime `evidence/live-preflight.txt`.
- Docker prerequisites installed, but registry readiness/image availability was
  not proved and no pinned image deployment was attempted. No executor grant added.
- Later recovery boots exhibited clocksource watchdog warnings, implausible raid6
  benchmark rates and a kernel task trace. A one-boot rescue argument for the newer
  installed kernel was attempted; its outcome was interrupted by server restart.
  No persistent GRUB change, reinstall or extra VM was made.

## Resumption, stop boundary and cleanup

At 12:41 local after server restart the original 09:57 preparation deadline was
already past. The user asked to continue, but did not explicitly reset the budget.
Ruling: do not silently reset the cap; admission remains held and this continuation
is limited to evidence preservation and closure. Acceptance was never started.

- VM was observed **saved**, not powered off; saved state and disk are preserved.
  Do not discard it or report successful guest cleanup/shutdown.
- Owned backend PID 399, proxy PID 400 and tunnel PID 712 were absent. Controller
  ports 22443/22444 were not listening; unrelated WSL SSH/DNS were not touched.
- Fresh DB online backup `evidence/pre-admission-backup.sqlite3` integrity `ok`.
  Final counts: jobs 0, tokens 0, hosts 0, ownership 0, operators 0.
- Guest operator key has **not** been removed, denial has **not** been proved, and
  guest temporary files/network state have **not** been fully reconciled. Cleanup
  remains BLOCKED pending bounded console access. No launcher or spent namespace
  was created; no agent enrolled; no Docker operation was admitted.
- Historical VM/DB/job/reservation/launcher remain excluded and untouched.

## Gate verdict and next approval boundary

| Gate | Verdict | Scope |
|---|---|---|
| Official SSH installation/listener | PASS | Observed before interruption |
| Strict-key login / fingerprint | PASS | Actual isolated WSL connection |
| Full console-to-connection identity | BLOCKED | Machine-ID transcription conflict |
| Exact helper / live TLS / artifact | PASS | Actual controller backend/proxy, guest client |
| Empty isolated DB / reservation | PASS | No ownership or product rows; no validation created |
| Pinned image readiness | BLOCKED | Not proved |
| Identity addendum approval | BLOCKED | Packet lines 158–162 require confirmation |
| Zero-Touch / enrollment / telemetry | BLOCKED | Not run, no admission |
| Docker lifecycle / recovery / redelivery | BLOCKED | Not run |
| Clock / real dashboard | BLOCKED | Not run; boot clock anomaly unresolved |
| Cleanup / denial / shutdown | BLOCKED | Controller stopped; guest saved, access retained |
| Release review | BLOCKED | Mandatory gates and historical finding remain open |

Before another job/token/launcher: authorize a bounded cleanup/preparation
continuation, resolve console identity and boot stability, prove pinned registry
path, rerun live preflight after resumption, and submit one complete identity
addendum for explicit confirmation as required by the existing packet. No existing
conditional approval is treated as that missing confirmation.

The historical `INSTALL_ADMITTED` reconciliation limitation remains an open
release-blocking finding pending explicit release-owner disposition or separately
authorized remediation/new frozen candidate. This session neither resolves nor
waives it; **release remains BLOCKED**, regardless of the transport checks above.
