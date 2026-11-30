# Fresh RC preparation and consolidated authorization — 2026-11-23

## State

**BLOCKED pending operator authorization and fresh-host gates.** Preparation is
complete; no Zero-Touch job, Docker install/execution, NimbusOPS sudo launcher or
acceptance network disruption has run. No push/merge/deployment. Historical guest
and c894809 evidence are excluded. Final documentation commit SHA is reported in
the approval message; runtime is refreshed from its Git archive before acceptance.

## Software and independent verification

- Policy commit: `5dbc027087662d23e4dd0e4c31541cf27f34beb7`.
- Artifact/pins commit: `915beb2bda9f0a191ffc5c6b16fa583314f31196`.
- Artifact: `nimbusops-agent-1.0.0rc2-fullmvp3-ubuntu24.04-amd64.tar.gz`.
- Artifact SHA256: `4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e`.
- New DEPLOY reference, through normal catalog and executor:
  `nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8`.
  Registry raw manifest and config hashes checked: **platform manifest**, not
  index; OCI image manifest; config OS/architecture **linux/amd64**. Parent index
  remains `sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10`.
- Exact digest only for new deployments; mutable tags, malformed/non-string refs,
  aliases and other digests rejected. Legacy inventory keeps actual image strings;
  tracked legacy STOP/START/RESTART uses ownership/container identity, not new pull.
- TDD RED: 8 contract failures, then 2 malformed-type failures. GREEN coordinator
  contract run 47/47. Full suite after artifact pin: **630 passed, 11 skipped**,
  3 dependency deprecation warnings; `python -m pytest -q`, exit 0, 142.07 seconds.
  Skips are not live-host proof. First policy-only full run timed out; superseded.
- Frontend full suite on policy commit: **241 passed / 33 files**; after pin update
  relevant installer/TLS tests **23 passed**; final type/build exit 0. Existing
  cbe96b8 UTC/Jakarta/status regressions retained; no visual redesign.
- Fresh-context review: **82 passed**, no Critical/Important findings. Packaged
  11 agent/installer/CA source files independently matched `git show` source;
  wheel lock hashes verified. Artifact hash served by proxy matches local pin.
- Browser/demo evidence is in `FULL_MVP_LOCAL_DEMO_2026-11-23.md`. One coordinator
  asynchronous rerun lost Vite mid-journey and hit cp1252 diagnostics; this is
  recorded separately from the prior complete 19/19 run, not silently discarded.
  Independent foreground UTF-8 rerun on unchanged 915beb2 subsequently **19/19
  passed**, zero page errors/non-GET provisioning; owned ports closed afterward.
  Earlier Vite termination cause is not established by logs; no product fix made.

## Verified independent guest

| Identity | Verified value |
| --- | --- |
| VM | NimbusOPS-Fresh-RC-20261123 |
| VM UUID | fa410fc2-0a17-4d14-9a75-656e8d2af0cf |
| Disk UUID | 0a8f7bd8-3024-49fe-a13f-8b04cbfb3d3b |
| Hostname | nimbusops-fresh-rc |
| OS | Ubuntu 24.04.5 LTS, x86_64 / amd64 |
| Machine ID | 17f1036a9b5c4dd6af727126b2ba0b21 |
| NAT IPv4 | 10.0.2.15/24 (not directly routable from WSL) |
| SSH ED25519 fingerprint | SHA256:qgNKBTZBw9sfRutrdVCctYmXe9LT4DAOR1y0YDNo2eQ |
| SSH | Windows 127.0.0.1:22243 → guest:22, rcoperator key-only |

Console cloud-init printed the installed host fingerprint; strict SSH subsequently
matched it. Protected known-host file is external. Ubuntu ISO checksum was verified
in prior preparation; installer media-info and installer journals remain on guest.
No clone, snapshot restore or historical disk. New `/var/lib/nimbusops` and
`/opt/nimbusops-agent` absent before acceptance. Fresh WSL SQLite state separately
created; no historical rows/tokens copied. No agent/Docker installed yet.

Installer kernel download was slow; preserved the running installer. Clean install
completed including security updates. First boot lacked openssh-server and final
installer config reset the early password lock. A clean-ISO rescue boot installed
only SSH prerequisites and locked bootstrap password again; installed boot now
proves `passwd -S` = **L**, key login succeeds, and `sudo -n true` is denied.
No broad/passwordless sudo was added. SSH root/password login disabled in prepared
config. Credential media is empty/unmounted; four exact generated unattended files
removed from Windows. Guest copies of installer/cloud-init configuration remain
root-protected; no secrets are copied into this report/repository.

## Endpoint/profile proven during preparation

- New WSL path `/home/david/nimbusops-fresh-rc-20261123/`; isolated venv/DB/pepper.
- Backend HTTPS `127.0.0.1:21443` in Ubuntu-24.04 WSL; Windows localhost forwarding.
- Caddy 2.11.9, downloaded checksum verified (SHA512), config validated; HTTPS
  same-origin proxy `https://localhost:21444`; binds loopback, admin API disabled.
  `/api/*` upstream validates dedicated CA; `/releases/*` immutable static files;
  frontend static dist with SPA fallback. No Origin rewriting or insecure upstream.
- Strict SSH reverse forwards: guest `127.0.0.1:21443/21444` → Windows loopback
  → WSL backend/proxy. Guest curl with scoped CA returns 200 at both health URLs;
  guest proxy download artifact hash matches **4d9e74…a5460e**. Windows and WSL
  health calls also pass CA verification. Health build initially unknown due wrong
  env name; corrected to `NIMBUSOPS_BUILD_SHA`, actual source archive independently
  established; final build marker refreshed after documentation freeze.
- Dedicated CA fingerprint SHA256
  `fa4baf73f09c7130ea80b2379ec3192803842d25e9e14c811a62a99d975b0a74`;
  short-lived localhost/127.0.0.1 certificate, no machine-wide trust changes.
  Browser trust must be scoped to this acceptance CA, never ignore TLS errors.
- Proposed app port is **guest loopback 18080**, matching the normal product
  template (not the earlier unimplemented 28081 proposal). Optional Windows-only
  SSH local forward `127.0.0.1:28081 → guest:18080` for manual observation.
- Telemetry canonical systemd service: dedicated non-root account, no Docker group.
  Separate temporary executor identity/profile with root-equivalent Docker access;
  exact managed ownership labels, 0.25 CPU, 128 MiB memory/swap, PID 64, loopback
  binding; no mounts/privileged mode. Live Engine verification remains unexecuted.

## Requested approval (one guest, one session)

Approve the final SHA reported with this packet, artifact/hash and image above,
and sign off use of nginx 1.27.5-alpine at that immutable platform manifest **for
local acceptance only**, plus the exact temporary executor and private-CA/Caddy
profile. Registry identity is not a vulnerability/security certification.

Budget: existing local VM **2 vCPU / 3 GiB / 25 GiB dynamic disk**, disk file about
4.43 GiB at preparation; one test container, **90 minutes**, zero cloud spending.
No public listeners. Permit normal registry/package egress for signed Ubuntu
packages and the approved image only.

Authorize:
1. Install missing Python3/venv/CA/Docker prerequisites, protected CA/config/state,
   dedicated telemetry and executor users/units; no historical infrastructure.
2. One console/rescue preparation step if necessary (operator password is locked)
   to create a narrowly reviewed root launcher and sudo rule **for one new
   Zero-Touch job only**, with fresh token/DB/approval/identity and spent marker.
   No broad sudo, old launcher rearm or historical replay.
3. Zero-Touch via product path, ephemeral Docker permission only for separate
   executor; DEPLOY/STOP/START/RESTART via queue; read-only Engine/inventory probes.
4. Controlled agent/backend restarts, pending-result and same-operation recovery;
   bounded UID/connection-specific interruption (maximum 60 seconds per interval,
   automatic expiry/finally cleanup) for journal/redelivery scenario. Preserve
   operation IDs, one RESULT event and single-executor-call evidence for that
   bounded scenario; no universal exactly-once assertion.
5. Cleanup only newly labeled resources: remove container, revoke executor Docker
   access/backend identity and sudo grant, prove denial, restore network/tunnels
   and stop acceptance-only services as appropriate. Retain protected DB/journals
   and sanitized evidence before shutdown. Preserve usable synthetic demo.

## Clock and completion contract

Before cross-host claims take ≥20 backend t0/t1 samples bracketing guest UTC g,
with backend monotonic elapsed time. Estimate guest−backend offset
`g−(t0+t1)/2`; uncertainty ≥RTT/2 + clock resolution + wall/monotonic discrepancy.
Retain raw samples/minimum RTT/spread/sync status; repeat after restart and at end.
Use same-host monotonic clocks for local duration. Cross-host ordering only when
uncertainty intervals do not overlap; otherwise report correlation/uncertainty.

Release remains BLOCKED until new frozen-runtime provenance, Zero-Touch/enrollment/
non-root service/heartbeat/telemetry, restart/outage/backend recovery, real pinned
Engine lifecycle/isolation/inventory, journal/redelivery, real timestamp/probe UI,
TLS/proxy negatives, permissions, cleanup, and operator image/executor/proxy sign-off
are evidenced per gate. Push, merge and deploy still require separate approval.
