# Candidate finalization and fresh guest preparation — 2026-11-23

## Scope / verdict

**BLOCKED.** Local code verification is not fresh-host acceptance. No push,
merge, deployment or privileged NimbusOPS acceptance was authorized or executed
in this batch. Candidate SHA is recorded by the final response / subsequent
status entry, not a self-referential hash in its own commit.

Historical tested software remains `c8948098825aced60f07db9be69ce1b6ed5e2950`.
Commit `08b906d` checkpoints exactly the three original acceptance documents.
Their reused-guest classification, initial false probe and later manual HTTP 200
remain unchanged. Git history preserves that exact status snapshot.

## Patch / verification

- Shared UTC parsing for offsetless backend ISO date-times; explicit Z/offsets
  unchanged. Both formatUtcTime and ageSeconds use this boundary.
- Operation outcome, reported container state and last HTTP probe are separate.
  No current readiness inferred from operation success or a historical probe.
- API has no probe-specific timestamp: UI explicitly says probe time unavailable.
  `reported_at` remains report time, never relabeled as probe time. Manual probes
  remain separate observations; historical evidence is not edited.
- RED: UTC formatter tests passed on original code; Asia/Jakarta failed two cases
  (seven-hour display shift and incorrect future age). Five new status cases
  failed against original UI. GREEN: UTC formatter 8/8; Jakarta targeted 45/45.
- Frontend full suite: **241 passed / 33 files**. React Router future-flag warnings
  remain. `npx tsc -b` exit 0; `npm run build` exit 0.
- Chromium: **6 passed**, false/true/null HTTP probe in UTC and Asia/Jakarta,
  desktop 1280×900, no app-row horizontal overflow. Mocked API only, not live
  acceptance. Harness `frontend/scripts/e2e-status.py`; screenshots external in
  `C:/Users/user/AppData/Local/Temp/opencode/nimbusops-status-*.png`.
  Initial harness failures intercepted `/src/api/` modules with an overbroad
  route; fixed to `/api/v1/`. No product workaround used.
- Fresh-context scoped review: no Critical/Important findings. Browser matrix
  does not cover mobile/full state matrix or independently assert viewer controls;
  these remain coverage limitations. Backend/agent suites not rerun: no changes
  to those sources or the existing immutable artifact.

## Guest actually prepared

- New registered VM: `NimbusOPS-Fresh-RC-20261123`.
- VM UUID: `fa410fc2-0a17-4d14-9a75-656e8d2af0cf`.
- New dynamically allocated VDI, 25 GiB, UUID
  `0a8f7bd8-3024-49fe-a13f-8b04cbfb3d3b`.
- Disk: `C:/Users/user/VirtualBox VMs/NimbusOPS-Fresh-RC-20261123/fresh-system.vdi`.
- 2 vCPU, 3072 MiB RAM; NAT only; SSH forwarding `127.0.0.1:22243 → guest:22`.
  Clipboard/drag-drop disabled. No historical disk/snapshot/clone attached.
- Clean installation launched from local Ubuntu Server 24.04.5 amd64 ISO.
  SHA256 `97f3d7ffb032c3eb3b23d2c8be9cc76e60c2c1f2c0146ba5ba9fe01cafae0fd8`
  matches Ubuntu HTTPS SHA256SUMS. No signature verification claimed.
- Intended hostname `nimbusops-fresh-rc.local`, account `rcoperator`, UTC.
  Last console observation: installation configuring target / installing kernel;
  **installation completion not verified**. Machine ID, installed OS IP and
  console SSH host-key fingerprint therefore **NOT YET VERIFIED**.
- No NimbusOPS acceptance state, token, sudo launcher, Docker executor, package
  preparation or private CA has been installed. New acceptance state must be
  created after installation; never reuse the old database or guest credentials.
- VirtualBox unattended tooling prints its generated login credential; treat that
  bootstrap credential as exposed to local logs and rotate/disable it before
  acceptance. It was not saved in repository files. Retain installation artifacts
  protected outside Git until installation finishes, then remove credential media.

## Immutable image compatibility blocker

Registry API lookup of `library/nginx:1.27-alpine` returned OCI index digest
`sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10`.
Its linux/amd64 manifest digest is
`sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8`.
Proposed exact reference:
`nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8`.
This is registry evidence, not a guest pull/inspection or security approval.

Backend template `backend/app/services/deployments.py:110` and agent
`APPROVED_IMAGES` in `agent/nimbusops_agent/docker_exec.py:36` hard-code the mutable
tag. The proposed digest is not supported by this frontend-only patch. Do not
retag, override the allowlist in a harness, or claim digest enforcement. A separate
regression-first backend/agent policy patch, rebuilt pinned artifact and another
frozen SHA are needed before authorizing digest-based integrated acceptance.

## Proposed acceptance packet (INCOMPLETE — not an authorization request)

Complete guest identity and resolve image compatibility before requesting one
consolidated approval bound to the final SHA:

- Local-only budget: one guest, 2 CPU / 3 GiB RAM / 25 GiB virtual disk; proposed
  acceptance limit 90 minutes, no cloud spend, at most one labeled demo container.
- Proposed new backend HTTPS loopback `127.0.0.1:21443`, guest reverse tunnel
  `127.0.0.1:21443`; browser HTTPS same-origin private-CA proxy on
  `127.0.0.1:21444`; application guest loopback `127.0.0.1:28081`.
  Port availability/config validation still required. No public binds.
- New private CA and strict certificate/hostname validation for agent/backend;
  browser trust via scoped acceptance trust, no Origin-rewriting shortcut claimed
  as production proxy acceptance. Validate proxy config and exact secure origins.
- Non-root canonical telemetry-only systemd service; separate temporary Docker
  executor identity. Docker-group access is root-equivalent, not a sandbox.
- Approval must include prerequisite package installs, protected CA/state/users,
  one-use reviewed root launcher and narrow sudo policy, one new Zero-Touch job,
  explicit executor enablement, DEPLOY/STOP/START/RESTART, read-only inventory,
  backend/agent restarts and bounded UID-scoped outage with automatic cleanup.
- Limits: 0.25 CPU, 128 MiB memory/swap, PID 64, no privileged mode/mounts,
  exact managed/deployment labels. Verify actual Engine inspect, not config alone.
- Cleanup: verify labels before removing only new containers; revoke Docker group
  and backend identities; remove sudo grant and prove denial; remove test firewall
  rules/tunnels/proxy; protect journals/DB backups and sanitized evidence. No old
  launcher rearm, snapshot restore, historical replay or unrelated process stops.

### Clock-offset plan

Before chronology claims, collect at least 20 read-only backend→SSH→guest clock
samples with backend wall-clock t0/t1 bracketing guest UTC g, plus monotonic elapsed
time. Estimate guest-minus-backend `g - (t0+t1)/2`, uncertainty at least RTT/2 plus
clock resolution and observed wall/monotonic discrepancy. Retain raw samples,
minimum-RTT sample, spread and clock-sync status on both systems. Repeat after
restarts and at end to bound drift. Claim ordering only for non-overlapping
uncertainty intervals; otherwise report correlation, not exact ordering/latency.

### Gates to rerun on the actual final acceptance SHA

UTC/age display and Applications browser observations; fresh-host identity;
Zero-Touch/service/enrollment/telemetry; CA negatives and target proxy/origin;
real Engine digest/lifecycle/isolation/ownership/inventory; backend restart and
pending results; interrupted result transport/claim-generation recovery; clock
calibration; POSIX permission selection; cleanup and image/executor/proxy sign-off.
No universal exactly-once claim is permitted.
