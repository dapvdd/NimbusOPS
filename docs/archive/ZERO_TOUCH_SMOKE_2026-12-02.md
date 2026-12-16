# Zero-touch registration smoke check — 2026-12-02

**NOT ACCEPTANCE, NOT A RELEASE GATE.** The VM identity
`NimbusOPS-Fresh-RC-20261123` (`17f1036a9b5c4dd6af727126b2ba0b21`) was already
used in the 2026-11-23 attempt and the runbook requires a new guest/operator
identity plus an approved packet for another acceptance. This run only exercises
the Model A code paths against a real target. No install, confirm or enrollment
was performed.

## Setup

- Isolated backend `127.0.0.1:53175` from this worktree; copied P0 database,
  copied `ssh-targets.json`, own `ssh-profiles.json` (`zt-live`), own
  `tunnel-specs.json`.
- Flags: `NIMBUSOPS_PROBE_CA_FILE`, `NIMBUSOPS_TUNNELS_ENABLED=1`,
  `NIMBUSOPS_AUTO_PREFLIGHT=1`. Existing P0 runtime on 53075–53077 untouched.
- Target: `rcoperator@127.0.0.1:22243`, host key verified against the pinned
  `known_hosts-fresh-rc` (`StrictHostKeyChecking=yes` throughout).
- CA source: `C:\tmp\nimbusops-p0\demo-tls-v2\ca.pem`.

## Observed

| Step | Result |
| --- | --- |
| `POST /provisioning/targets` | `201`, response contract unchanged (`id`, `hostname`, `address`) |
| Public CA push | `PUSHED` / `PROBE_CA_READY` at `~/.nimbusops-ca.pem`; remote SHA-256 equals local SHA-256 (`ebbb4bb6…`) |
| Tunnel spec | `reverse-28443-freshrc` written atomically to the sidecar next to the isolated targets file |
| Tunnel start | `FAILED` / `TUNNEL_START_FAILED`, reason: readiness probe could not validate TLS to `https://127.0.0.1:28443/api/v1/health` |
| Auto preflight | `FAILED` / `PREFLIGHT_REJECTED` — `rcoperator` has no non-interactive sudo, as required by the gate |
| Runner pins | `200`, `mode=SUDO_N`, `code=NO_HASH_PINNED_RUNNER` — read-only, nothing written |
| Registration | still succeeded; readiness failure did not roll it back or block operator review |

Tunnel failure cause is environmental, not a product path defect: the pushed
CA is `CN=NimbusOps P0 demo CA v2` (expired 2026-11-27) while the running proxy
serves a leaf issued by `CN=NimbusOps Issuing CA`. The SSH forward itself was
admitted (tunnel logs empty, process present) and the script stopped its own
process on timeout, leaving no stray listener.

## Defect found and fixed

`start_tunnel` invoked `tunnels.ps1` without telling it which sidecar contained
the new spec, so the script fell back to `C:\tmp\nimbusops-p0\tunnel-specs.json`
and rejected the dynamic name (`Unknown tunnel name`). Fix:

- `backend/app/provisioning/transport.py`: pass the written spec path as
  `NIMBUSOPS_TUNNEL_SPECS_FILE` to the script process.
- `scripts/p0/tunnels.ps1`: fall back to `tunnel-specs.json` beside
  `NIMBUSOPS_SSH_TARGETS_FILE` when the explicit variable is unset.
- `backend/tests/test_zero_touch_add_server.py`: regression for the env wiring.

## Verification after the fix

- `python -m pytest -q` → `738 passed, 12 skipped`
- `python -m pytest backend/tests/test_zero_touch_add_server.py -q` → `20 passed`
- `powershell -NoProfile -NonInteractive -File scripts\p0\test-tunnels.ps1` → PASS (parser, ownership, foreign listener, duplicates, PID reuse, forward admission)
- `npm test` → `272 passed`; `npm run build` → tsc + vite build clean

## Still open

- Fresh-host acceptance needs a new guest and identity, an approved packet and
  operator disposition; nothing here counts toward it.
- Tunnel `STARTED` cannot be shown live until the controller proxy certificate
  and the pushed probe CA match (operator-owned PKI, expired CA in this lab).
- Dashboard confirmation click remains operator work in a browser.
- Dependency security gate remains OPEN (see `docs/archive/FULL_MVP_RC_STATUS.md`).

## Run 2 — CA fix, verified live on Demo2 (2026-12-02 ~11:21 WIB)

**Fix (backend/app/provisioning/trust.py):** `read_public_ca` now parses every
PEM certificate with `cryptography` and rejects the bundle before anything is
copied when a certificate is not yet valid (`PROBE_CA_NOT_YET_VALID`), expired
(`PROBE_CA_EXPIRED`), or expiring within 30 days (`PROBE_CA_EXPIRING_SOON`).
The expired v2 CA would now fail loudly at registration instead of being
pushed and breaking the tunnel probe later. Tests:
`backend/tests/test_zero_touch_add_server.py` — `make_ca` fixture now mints a
90-day CA; 4 new tests (expired / expiring-soon / not-yet-valid / push fails
for expired without copying) → **24 passed** (was 20).

**CA source:** the probe CA is now the Issuing CA,
`C:\tmp\nimbusops-p0\nimbusops-issuing-ca.pem` (copy of the public cert from
`C:\ProgramData\NimbusOps\always-on\pki\issuing\issuing.pem`,
SHA-256 `b2bfe04a…`, valid to 2029-11-28; it issues the current proxy leaf
`CN=127.0.0.1`, verified with `openssl verify -partial_chain`). The expired
v2 CA (`C:\tmp\nimbusops-p0\demo-tls-v2\ca.pem`, expired 2026-11-27) is no
longer referenced by the push path (the code takes its source only from
`NIMBUSOPS_PROBE_CA_FILE`; no v2 references remain in
`backend/app/provisioning/`).

**Live verification on Demo2 (enrolled, healthy; NOT acceptance):**

| Step | Result |
| --- | --- |
| Public CA push | `PUSHED` / `PROBE_CA_READY`; remote SHA-256 equals local (`b2bfe04a…`) |
| Guest probe via existing reverse tunnel | `curl --cacert ~/.nimbusops-ca.pem https://127.0.0.1:28443/api/v1/health` → **200** |
| Dynamic tunnel spec | `reverse-28443-test1` written atomically to the zt-live sidecar |
| Dynamic tunnel start | `FAILED` — `remote port forwarding failed for listen port 28443`: Demo2's `127.0.0.1:28443` is already bound by the production `reverse-28443-demo2` tunnel, so a second `-R` cannot bind. Test artifact, not a product defect: the spec was read from the sidecar (the fixed path) and ssh launched; only the bind collided. A fresh guest without a 28443 listener is required to show `STARTED`. |

**Fresh VM smoke re-run — BLOCKED by the guest, not by the code.** The
fresh VM (`NimbusOPS-Fresh-RC-20261123`) failed to finish booting 3 times
after clean starts (10:07, 10:32, 10:46, plus a clean poweroff+start at
11:02): it wedges in initramfs at "Loading essential drivers", guest clock
frozen near VM-time 24s, VBox.log silent for 10+ minutes while the VM process
burns a full CPU core. The first boot (10:07) did reach SSH at 10:21, so the
guest can boot; later boots wedged. Two driver bugs found and fixed along the
way (both in the smoke harness, not the product): processes started over SSH
die when the session drops — the driver now runs as a Scheduled Task; and
`VBoxManage startvm` on a running VM RESETS it — the driver now probes the
forwarded port (22243) instead of trusting `list runningvms` from a task.
The isolated backend + API drive were never reached in run 2 because SSH
never came up; no install, confirm or enrollment was performed. The VM was
left running for the operator to inspect.

**Full-suite verification (2026-12-02 ~13:38 WIB, re-run as Scheduled Task ZT-FullTests2 after the first run was killed mid-pytest when the laptop slept):** pytest **742 passed, 12 skipped** (118.8s); 	est-tunnels.ps1 **PASS** (all 8 assertions); npm test **272 passed** (36 files); 
pm run build clean (built in 1.84s). The fresh VM was in saved state when checked at 13:33 WIB (saved with the laptop sleep), not running.
