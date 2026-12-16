# Current local P0 rehearsal — 2026-11-25

This record supersedes the long interactive preparation block in
`P0_LIVE_REHEARSAL_RUNBOOK.md`. Do not paste that old block or use its broad
container teardown. The live run reached installer start, but stopped on an
uncertain SSH outcome. No app has been deployed.

## Verified ADMIN_PREP

- Initial HEAD: `a017e6fc056374bc0734798d62016c3b59896206`, branch
  `integration/full-mvp-rc`, clean before this batch.
- All four Windows P0 listeners were absent following the reported server
  restart. Restored backend, worker, Vite and HTTPS proxy as detached processes,
  using the existing rehearsal database. No database edits or seed rerun.
- Read-only database check: zero hosts, bootstrap tokens, provisioning targets,
  jobs and ownership rows. Existing ADMIN account preserved. The former pepper
  existed only in the dead process environment; a new private persistent runtime
  pepper invalidates the old browser session. Fresh UI login succeeded.
- VM machine ID: `aad2ec2ba41a4093ba48bf984d1d9f2d`.
- Rehearsal helper and sudoers absent; global timestamp rule absent.
- Existing rehearsal CA root-owned mode 0644, SHA-256
  `76a6b5ca323495e6877067f0dbf9912aa1cc3aab99543e7b4058eae0ffc5224c`.
- Historical CA remains
  `5b8c2e8deaf6657f75dd57cee3007e8a5b43473b5f000a378c78e4a345fd3b7e`.
- VM HTTPS health succeeded using system trust. Downloaded artifact SHA-256:
  `0598a5472e8fcf33ab05805921a3eb18cc57294d51ef63ca1664d401021744a0`.
- Transferred `scripts/p0/admin-prepare.sh` to
  `/home/ubuntuserver/nimbusops-p0-admin.sh`; remote `bash -n` passed, ASCII/LF
  file; remote SHA-256 matches
  `7944519527e3eeef2c67b2205147d4b53a5f2b76c895fcfe2a2b2c2d9940671e`.
- Follow-up check: dashboard returned HTTP 200 and the VM HTTPS health probe
  returned `status: ok`; the limited admin helper was still absent. No product
  provisioning or app verification was performed.
- Draft Windows tunnel controls: live `status` reported both existing forwards
  healthy and `start` reused them. Do not use the draft for `stop` or fresh
  launch yet: review identified a PID-reuse risk in `stop` and a gap in proving
  reverse-forward admission. Neither existing forward was interrupted.

Run in the VM terminal:

```sh
sudo bash /home/ubuntuserver/nimbusops-p0-admin.sh
```

Expected terminal marker: `READY_FOR_P0_REHEARSAL`. The file runs in its own
shell, reuses the identical CA, rejects unknown collisions, and validates
sudoers before enabling only the limited runner. Product root payload pin:
`a013624bf480d1a8193865a24923bd8b80386b5cf700982293317eb965f01a26`.

## PRODUCT_LIVE — blocked, preserve the existing job

- Windows Chromium registered target `c48c65d1-7420-46f5-9c35-8a0e8d2d7d0f`
  (HTTP 201). The initial preflight HTTP 409 was traced to an overbroad ACL on
  the controller key copy, CRLF conversion on Bash stdin, and invocation of
  the root-only helper without `sudo -n`. Tightened the controller key ACL and
  fixed both code defects without changing the VM helper, sudoers, or payload.
- Runtime source commit: `e72f7d32416d2c4096f9d695e2987eaccc2193c3`.
  Verified running backend/worker command, owner, cwd and `PYTHONPATH`, Vite
  command/cwd, and the corresponding source files against that commit. No
  `NIMBUSOPS_BUILD_SHA` is set in the processes, so health still says `unknown`.
  Backend suite: 490 passed, 10 skipped.
- Preflight HTTP 200; confirmation HTTP 202 created job
  `fe7aaf42-5140-4cc0-9a26-39ca6c7d23c5`. The job verified the archived agent
  against the full SHA-256 above and emitted `INSTALL_PHASE_INSTALLER_STARTED`.
  The last installer observation was `INSTALL_TRANSPORT_FAILED` (SSH exit 255,
  no installer exit status). The product reported `VERIFYING`,
  `RECONCILIATION_REQUIRED`, `reconciliation_allowed=false`, `retry_allowed=false`.
  Do not confirm again, re-enroll, or reconcile this job while disallowed.
- VM read-only checks: demo directories/venv were partially created, demo unit
  and identity were absent, no installer subprocess observed, and the historical
  agent remained active with unchanged CA hash. The transport cause is not
  established. The Hosts API returned zero hosts; no enrollment, telemetry,
  Docker authorization, deployment, Stop/Start, or recovery was verified.
- Windows Chromium dashboard returned HTTP 200; the app navigation returned
  `ERR_CONNECTION_RESET` (no HTTP status). Existing SSH forwards remain in use;
  neither was stopped. Screenshots and JSON records are in the private session
  directory below (`PRODUCT_LIVE_preflight.png`,
  `PRODUCT_LIVE_setup-reconciliation-required.png`, `PRODUCT_LIVE_setup-result.json`).

## Follow-up diagnosis and local recovery changes

- The job reached its deadline and now reports `FAILED / INSTALL_ADMITTED /
  RECONCILIATION_REQUIRED`; both eligibility flags remain false. Read-only
  inspection found its token expired, unconsumed and unbound; ownership is
  `HELD` with matching generation, and the Hosts API still shows zero hosts.
- VM journal: the installer SSH session (`session-34.scope`) opened the sudo
  command at 14:54:49 UTC, received a client disconnect at 14:57:22, then
  created the demo service user and Docker group membership at 14:57:46.
  The package is present in the demo venv, and the installer opened and closed
  a `runuser` session at 14:57:53–54 just before the scope ended. The installer
  was not killed at disconnect. No authoritative exit code was retained. A
  separate 175-second silent SSH probe completed normally; the trigger for
  the original client disconnect is not established.
- VM reverse health returned HTTP 200. The actual demo venv's default HTTPX
  client rejected the private certificate; explicit system CA verification
  returned HTTP 200. This reproduces the trust mismatch at the enrollment
  boundary without using the token. Default HTTPX trust and `curl` system
  trust were not equivalent. No disk-capacity or memory-pressure cause was
  established. No demo unit, identity, or remaining installer was observed.
- Local adapter changes align `prepare-ca.py` with the demo service path when
  an explicit CA is configured. Archive source and hash are unchanged; an
  explicit CA changes the wrapper pin. The current helper is unchanged.
- Opt-in `NIMBUSOPS_DURABLE_INSTALL=1` is **not enabled live**. It creates a
  root-controlled remote claim and terminal record for new job bindings and
  reconnects read-only under the instance lock. It cannot retroactively
  prove this old job's exit. A scoped helper update would have to pin both
  the generated launcher and result reader before live enablement.
- Optional read-only root evidence script: `/home/ubuntuserver/nimbusops-p0-inspect-legacy.sh`.
  Local/remote Bash syntax and ASCII/LF bytes verified; SHA-256
  `f89f41fad60fa6c8d9dd6a1607426583758924555840698b04f9db406661995c`.
  It checks the exact VM/lock and prints only redacted journal categories.
  It does not repair the job, release ownership, or assert an installer exit.

## Administrative cancellation for the legacy job

The old job has no trustworthy installer exit. Keep the configured target
unchanged until cancellation is completed; both phases check the original
policy and generation. Do not use the reconciliation endpoint.

1. Enable `NIMBUSOPS_LEGACY_CANCEL_JOB` on the backend for the exact job only.
   As the original ADMIN, `POST /api/v1/provisioning/jobs/{job_id}/administrative-cancellation`
   with `{"reason":"EXIT_RECORD_UNAVAILABLE"}`. The token is revoked and job
   processing blocked, but the reservation remains held.
2. After approval, run the verified [VM transition bundle](../../scripts/p0/complete-legacy-and-prepare-durable.sh)
   once. It rejects active execution and unexpected state, preserves verified
   demo files and the account, removes that account's Docker group membership,
   verifies agent HTTPS 200 with the demo CA without enrollment, and updates
   the scoped helper pins. It does not change the historical agent, historical
   CA, sudoers, or Docker objects.
3. As the same ADMIN, `POST .../administrative-cancellation/completion`. The
   backend verifies a root receipt via pinned SSH under the demo lock and
   rechecks revocation, no enrollment, and matching ownership before release.
   History records `CANCELLED / ADMIN_CANCELLATION_VERIFIED`, not an installer
   exit. Both calls are idempotent while the exact-job runtime setting is enabled.
4. Then update the existing target and profile with the explicit CA, enable
   `NIMBUSOPS_DURABLE_INSTALL=1` for the worker, and redo UI preflight and
   confirmation against the same registered target.

### Scoped CA correction for the failed transition

The first bundle stopped in the pinned release's `prepare-ca.py` before writing
the demo CA directory: the original rehearsal PEM was a self-signed server
certificate without `BasicConstraints` (`x509=1`, `x509_ca=0`). Keep the original
PEM and the system/historical trust stores unchanged. The revised bundle embeds
only the public demo CA, installs it at `/etc/nimbusops-p0-demo-ca.pem`, and uses
the pinned release helper to persist the demo agent bundle. The loopback proxy
must first serve the matching CA-signed leaf for `127.0.0.1`. The new source path
is the one to use in step 4, not in the old target's pre-completion policy.

The corrected bundle can resume recognized partial CA, group, or helper state;
it refuses unexpected state and does not enroll. Its CA checks report a bounded
reason without printing PEM data. The tokenless probe runs as the demo account
using the packaged interpreter, agent TLS context, and persisted bundle before
any receipt is written. Run the Linux CA regression with
`bash scripts/p0/test-transition-ca.sh` as root in a disposable environment.

`/run` is tmpfs: a guest reboot removes `/run/nimbusops-agent-install-demo.lock`.
A preparer must not require it to pre-exist. The bundle now reports the exact
lock cause (`lock-file-is-symlink`, `lock-file-not-regular`,
`lock-file-metadata expected=… actual=…`, `installer-active`), and recreates a
missing lock as root-controlled 0600 with `noclobber` before acquiring it. An
existing nonconforming file is never silently repaired. Regression:
`bash scripts/p0/test-transition-lock.sh` as root in a disposable environment.

## Exact UI flow

1. Windows dashboard: <http://127.0.0.1:53076/>. Existing private login is in
   `C:\Users\user\AppData\Local\Temp\opencode\nimbusops-ubuntu-p0-0xk_lcve\private-session.json`.
   Read it locally; do not paste its password or browser state into chat/git.
2. **Servers → Add Server → Automatic Setup**. Register hostname/user
   `ubuntuserver`, IP `192.168.56.107`, SSH port `22`, profile `ubuntu-p0`, machine
   ID above, instance `demo`. Explicitly check executor installation and set
   application access URL `http://127.0.0.1:53077/`.
3. Select the registered **Authorized target → Read-only preflight**. Review
   results, authorize changes, then **Confirm installation**.
4. Wait for `SUCCEEDED`, enrollment and fresh telemetry. Then **Servers → host
   → Overview → Docker**, check owner authorization and **Enable Docker for
   this host**. Executor installation and API deployment authorization are
   separate decisions.
5. **Deployments → Deploy** the supported pinned Nginx template. Record the
   operation result, actual container state and HTTP probe separately. Open the
   Windows application URL, then exercise **Stop** and **Start**.

Do not repeat registration of an identity owned by an active host/job. User
trial of an existing deployment is safe only through its own product controls;
another Add Server install requires a separately prepared authorized identity.

## Known boundaries still requiring work/evidence

- Current live profile still omits `ca_bundle`. Explicit namespaced CA handling
  has local regression coverage, not live enrollment evidence.
- Re-enrollment after successful automatic provisioning is blocked by held
  provisioning ownership. An agent restart recovery does not prove credential
  recovery, journal replay or redelivery.
- Local helper is rehearsal-specific; reusable targets use operator-managed SSH
  profiles and noninteractive privileges described by the product preflight.
- Azure acceptance waits for an existing VM endpoint/SSH port, username,
  supported authentication profile and installation permissions. No cloud VM
  creation is included.
- Do not teardown before the user completes their trial. Exact-owner teardown
  and independent revocation are documented in `../../scripts/p0/README.md`.

## PRODUCT_LIVE — completed on the existing VM (2026-11-26)

Verified cancellation: the exact legacy job `fe7aaf42-5140-4cc0-9a26-39ca6c7d23c5`
was completed through `POST .../administrative-cancellation/completion`
(HTTP 200). It is `CANCELLED / ADMIN_CANCELLATION_VERIFIED` with event sequence
14, `receipt_sha256=5ea77acfd7647ba44d54b6b586baf6ac47419cde3073b0f3ab2cc02be42b38e7`.
The old token `4296fc17-be84-4ab6-bd3c-b459f225e331` stays revoked and
unconsumed; there were zero hosts before the new admission. Evidence:
`ADMIN_PREP_cancellation-completion.json` and `ADMIN_PREP_post-cancel-readonly.json`
in the private session directory.

Runtime: local HEAD `1467ab68607b465b1f27eec36294fbee05c1c62b` on
`integration/full-mvp-rc`, tracked backend/scripts/docs tree matching HEAD,
no push or merge. Backend PID and worker use that checked-out tree via
`PYTHONPATH`; the worker has `NIMBUSOPS_DURABLE_INSTALL=1` and the exact-job
cancellation setting. The existing target `c48c65d1-7420-46f5-9c35-8a0e8d2d7d0f`
and profile `ubuntu-p0` now pin `/etc/nimbusops-p0-demo-ca.pem`.

Fresh Automatic Setup: preflight HTTP 200 (`identity: absent`), confirmation
HTTP 202 for job `d1ad2f7b-8c1c-4c13-bcb1-8acf5c5762bf`. Terminal state
`SUCCEEDED` has `installer_exit_status: 0`, `transport_exit_status: 0`, and
`FRESH_TELEMETRY_VERIFIED`. Host `49f25b7c-7948-428f-b1dd-5eac2269385d` is
`ONLINE / ENROLLED`, `agent_mode: executor`, fresh CPU/memory/disk telemetry,
and Docker was enabled only through the host's own ADMIN checkbox
(event `DOCKER_ENABLED`, actor `p0-demo-admin`).

Nginx demo: template key `nginx-demo`, image
`nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8`,
deployment `8825b6ae-61d6-410d-a21e-0dbc68a14731`, container
`nimbusops-nginx-demo-49f25b7c`. Operation results: DEPLOY
`dbe43dbf-754e-4f08-b827-a16864e99a4c`, STOP
`7efb0607-553f-46c5-b82c-5daa286e0ff4`, START
`993df4f5-945d-4990-8b39-de8af0b5c177` — all `SUCCEEDED`, with Engine states
`RUNNING → EXITED → RUNNING`. The agent inventory later confirmed `running`
for container id `4137f4df7e0a`. Windows Chromium independently returned
HTTP 200 and title `Welcome to nginx!` from <http://127.0.0.1:53077/> after
deploy and after Start, and a connection reset while stopped. The operation
results still report `http_ok: false` because the agent-side probe URL is
`http://localhost:18080/`; this is recorded separately from the browser HTTP
result and is not treated as a deployment failure.

Artifact hashes: release archive
`0598a5472e8fcf33ab05805921a3eb18cc57294d51ef63ca1664d401021744a0` (847343
bytes), demo CA and persisted bundle
`ebbb4bb6929e7cf1e1342fd7fba24544165a36567b0f5ebeb06af6c740088e22`, scoped
helper `96d04b4c83785439b1875071c1c7cff5925981ab2eb84692ca0e2e7941cc65f7`,
transition bundle `bd39ac8265402ce0436ee7d2929053c544d69b639e154e15151a4d9ddaeabd78`,
historical CA `5b8c2e8deaf6657f75dd57cee3007e8a5b43473b5f000a378c78e4a345fd3b7e`.
The demo agent runs as `nimbusops-agent-demo` (uid 993) in groups
`nimbusops-agent-demo, docker`; the historical agent remains active and the
sudoers file is unchanged. The demo is intentionally left running for trial.

Trial entry points (loopback only): dashboard <http://127.0.0.1:53076/>,
application <http://127.0.0.1:53077/>; sign in with the existing private ADMIN
account. Servers → ubuntuserver → Overview shows telemetry and Docker state;
Overview → Deployments shows the managed app with Start and Stop controls.
