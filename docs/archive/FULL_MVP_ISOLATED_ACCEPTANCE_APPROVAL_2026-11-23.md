# Isolated fresh acceptance — approval request

## Decision and authorization boundary

**PENDING APPROVAL; release remains BLOCKED.** This packet does not execute
acceptance, create a job/token/launcher, or authorize push/merge/deployment.
Test candidate: `86f642e8e5b1151055b7d50578ec553fbbc3c03a`, not documentation HEAD.
No product patch is proposed. A documentation commit does not refreeze runtime.

### Runbook ruling (checked against the frozen SHA)

`../FULL_MVP_OPERATOR_RUNBOOK.md:57-60` requires a new dedicated Ubuntu 24.04 amd64
guest, machine binding, SSH identity/known-host file, hostname, database and
operator identity. Lines 110-125 require explicit authorization for the new guest
and exclude historical guest/database/launcher/spent marker. Therefore:

- Independent backend/database **and new VM** is the supported path, subject to
  approval. It is a separate acceptance experiment, not a retry or release of the
  old reservation. New databases alone do not satisfy fresh-host independence
  (`FULL_MVP_RC_STATUS.md:105-108`).
- Reusing `nimbusops-fresh-rc` is **not justified by the runbook**. Prior checks
  support no enrollment, not an exception to the new-guest requirement. The
  runbook does not literally demand an OS without prerequisites: lines 114-115
  permit package installation and Docker only if absent. No prior NimbusOPS
  admission on the new guest is allowed; independent clean installation is the
  conservative implementation of the fresh-host requirement.
- Lines 96-106 prohibit replacing a database/snapshot to erase a failure. The
  old environment must remain intact and separately identified; its failure and
  unresolved reservation remain in canonical status, even if the new run passes.
- Lines 77-82 require reconciliation, not redispatch of an admitted uncertain
  job. They do **not explicitly make recovery of every historical failed job a
  release prerequisite**. The release matrix requires recovery/redelivery gates
  on the accepted candidate. This is not permission to call the old job resolved
  or to accept its product limitation without release-owner sign-off.

Alternatives: same VM plus empty DB fails the explicit new-guest requirement;
product reconciliation work is appropriate for restoring the old environment but
changes runtime and requires another frozen SHA. Neither is needed to prepare
this independent acceptance packet. User supplied this conditional route; no
runbook waiver or weakening of gates is proposed.

## Evidence preservation and open product finding

**OPEN — no supported reconciliation/release for an admitted pre-enrollment failure.**
Old job `fe14c634-b415-41a9-8ebe-eb9b416308f5` remains VERIFYING / INSTALL_ADMITTED,
reconciliation_required=True; hostname reservation HELD, generation 1.
`check_onboarding_ownership` rejects its hostname. The retry release in
`backend/app/services/provisioning.py:247-269` rejects admitted/token-bearing/
reconciliation-required jobs. Known exit 2 and absent Host row alone must not be
promoted to proof of rollback or current remote process termination.

Preserve old VM `NimbusOPS-Fresh-RC-20261123`, its disk, hostname, machine identity,
SSH trust, spent launcher/marker, job/token/event rows, database/pepper and online
backup, failure evidence and both session ledgers. Do not start its worker or
mount/write its disk. Do not clone its disk, copy its DB/rows/credentials into the
new environment, edit ownership, rename it, rearm, replay, or restore a snapshot.
Old protected runtime: `/home/david/nimbusops-fresh-rc-20261123/` in WSL
`Ubuntu-24.04`. Old temporary artifacts stay protected outside Git.

Product remediation, if separately authorized: prove installer/launcher/children
terminated and enrollment absent using trusted remote and backend evidence; revoke
and fence bootstrap consumption; atomically transition job plus ownership with
owner/generation comparisons and immutable operator evidence/audit event. Test
concurrent enrollment, worker completion, token consumption, competing admission,
stale generations, rollback and repeated requests/idempotency. Never release on
an absent process/Host row alone. Any patch needs a new SHA and acceptance approval.

## Proposed resources and isolation contract

One new independently installed VM `NimbusOPS-Isolated-RC-20261123`, proposed
hostname `nimbusops-isolated-rc`, Ubuntu 24.04 amd64, 2 vCPU / 3072 MiB / 25 GiB
dynamic disk. No historical disk, clone, snapshot or enrollment identity. New
key-only operator `rcisolated`, locked password and disabled password/root SSH.
Record actual VM/disk UUIDs, machine ID, hostname, IP, console-observed installed
SSH fingerprint and strict pinned-key check **before** job/token creation. Values
are not yet assigned/verified; this is a provisioning proposal, not a completed
machine-identity approval. Stop for an identity addendum/confirmation before
privileged acceptance if the approved identity cannot be bound unambiguously.

New protected WSL runtime root `/home/david/nimbusops-isolated-rc-20261123/`:
fresh SQLite DB (no historical import), pepper, operator/session credentials,
target policy, source archive, process logs and evidence. Empty CWD and explicit
environment must prevent repository `.env` or old DB fallback. Separate owned
backend/worker/proxy processes; no shared token store or old worker. Before
admission record resolved DB URL/path, initial zero jobs/tokens/hosts, unique
operator/target, build SHA, runtime/source and artifact hashes. Do not print secrets.

Proposed loopback ports, all checked unused before binding:
Windows SSH `22253` -> new guest `22`; WSL backend HTTPS `22443`, same-origin
HTTPS proxy/UI/artifacts `22444`; strict reverse forwards expose only guest
loopback `22443/22444`; backend application bind loopback only. Optional observation
forward Windows `28091` -> guest loopback `18080`. No public listener, proxy admin
API, Origin rewriting or global CA trust. No changes to old ports/services.

New scoped private CA/server certificate with localhost SAN, checked validity,
scoped browser trust and verified upstream TLS. Guest CA path
`/etc/nimbusops-acceptance/isolated-rc/ca.pem`, root-owned file and ancestors,
no symlinks or group/world writes. Public certificate only; private keys remain
protected on controller. Use frozen target policy with this exact CA path.

Artifact: `nimbusops-agent-1.0.0rc2-fullmvp3-ubuntu24.04-amd64.tar.gz`, SHA256
`4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e`.
Only normal backend -> agent DEPLOY with
`nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8`.
No retag, harness image replacement or allowlist bypass. Telemetry account remains
non-root without Docker group. Separate temporary executor has root-equivalent
Docker access: uniquely labeled owned container, loopback 18080, 0.25 CPU,
128 MiB memory/swap and PID 64, no host mounts or privileged mode.

## Ordered execution contract — only after approval

1. Provision independent guest and bind/confirm identity as above. Verify clean
   product state and missing prerequisites; install only approved Python/venv/CA/
   Docker/SSH packages. Archive frozen source, compare shipped sources and pins;
   health build marker alone is not provenance. Establish isolation proof.
2. Stage CA and helper under dedicated root-controlled paths through scoped
   console preparation. Validate the helper bytes against frozen
   `deploy/prepare-ca.py` (SHA256
   `aeaa45c348ede5f587e047c93d31f46845571d6aaa560523c179156e973d34a6`). Run
   `python3 /etc/nimbusops-acceptance/isolated-rc/prepare-ca.py /etc/nimbusops-acceptance/isolated-rc/ca.pem`
   without `--persist`; require exit 0, preserve root UID/mode/ancestor evidence.
   This invokes the installer's exact checked_bundle checks, not a weaker copy.
3. **Before any job or bootstrap token**, from installed guest fetch HTTPS health
   and the immutable artifact through actual `https://localhost:22444` proxy path
   using this CA; verify curl exit, hostname/certificate verification and artifact
   hash. Use fail-closed shell/pipefail or hash a successfully downloaded file.
   Check proxy config/upstream TLS and negative CA/hostname cases without `-k` or
   disabled verification. Failure means configuration repair and full preflight
   rerun, never dispatch. Stage no tokenized payload before this gate.
4. After preflight passes, create one new product validation/approval, job, token
   and job-bound one-use launcher/spent namespace on this guest. Narrow reviewed
   sudo permits only exact launcher/required evidence actions, never arbitrary
   shell or old paths. Launcher must match actual installer payload, including
   real input binding; placeholder capture is not dispatch evidence. Run once via
   normal provisioning worker; preserve phases and numeric installer/transport
   exits separately. Require job SUCCEEDED, new enrolled identity, non-root
   systemd service and fresh heartbeat/telemetry. Ambiguity stops dispatch/retry.
5. On Zero-Touch pass, in the same session run queue DEPLOY/STOP/START/RESTART,
   Engine identity/ownership/resource/network isolation, inventory and real HTTP
   probes. Prove template/image stays exact through backend and executor.
6. Run controlled agent/backend restarts, same-operation pending-result recovery
   and interrupted-result redelivery. Bound each owned UID/connection-specific
   outage to <=60 s with automatic expiry/finally cleanup. Preserve operation,
   claim-generation, journal and executor invocation evidence; never delete a
   journal to force execution or claim universal exactly-once.
7. Take >=20 backend-bracketed guest clock samples with monotonic duration, RTT,
   offset/uncertainty and sync status; repeat after restart/end. Use real browser
   data for UTC/Asia-Jakarta ages and separate operation/container/HTTP probe
   status. Windows-guest clock or synthetic fixtures do not substitute.
8. Reserve cleanup time: preserve protected DB online backup/integrity, journals,
   events and sanitized evidence; remove only owned containers, revoke temporary
   sudo and executor group/backend access, prove denial, remove bounded network
   rules, stop owned worker/backend/proxy/forwards/services, power off guest and
   detach media. No broad process kills/deletes. Retain spent marker and ledger.

## Requested approval, budget and final ruling

Approve **preparation of the proposed independent VM and isolated runtime**, then
identity addendum confirmation before privileged acceptance. Approve one local
acceptance action on SHA `86f642e8e5b1151055b7d50578ec553fbbc3c03a` with the artifact,
image, private-CA/proxy and separate executor profile above, subject to that
identity confirmation and all pre-admission gates. No existing approval is reused.

Proposed acceptance session: <=90 minutes including >=20 minutes cleanup reserve;
stop effects by minute 70. VM OS preparation is a separate pre-acceptance phase,
not an undisclosed extension of execution time; its time/resource cap must be
approved before provisioning (proposed <=90 minutes). Zero cloud spend; normal
Ubuntu package and exact-image registry egress only. No DavidLab/Azure/production,
historical VM access, push/merge/deploy, broad sudo, replay or snapshot restore.

Every gate is currently **NOT RUN** for this new environment. Keep canonical
BLOCKED until all live gates, cleanup and explicit release sign-off are reviewed.
If isolated acceptance passes, record PASS for that experiment only; retain the
old FAIL and open reconciliation finding. If release review treats that finding
as mandatory, remain BLOCKED until the separately approved fix and new-candidate
acceptance pass. Silence in the runbook is not release sign-off.
