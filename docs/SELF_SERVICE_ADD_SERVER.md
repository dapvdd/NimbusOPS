# Self-service Add Server — operator guide

This guide covers onboarding an **existing** Ubuntu 24.04 machine (local or an
already-created Azure VM) through the dashboard. It does not create cloud
resources, change database rows, bypass TLS/SSH verification, or grant broad
passwordless sudo. The live local demo host and its deployment stay untouched.

## Live dashboard

- Dashboard: <http://127.0.0.1:53076/>
- Existing demo application: <http://127.0.0.1:53077/>
- Sign in with the existing private ADMIN account.

## What the product already does

`Servers → Add Server` opens `/servers/new` → **Automatic Setup**. As ADMIN you
can register a target, run a **Read-only preflight**, tick the authorization
checkbox, press **Confirm installation**, follow the job, then open the host
with fresh heartbeat/telemetry. Failed or interrupted jobs are not blindly
retried; the UI offers `Recover same confirmation`, `Refresh job status`,
`Reconcile this failed installation`, or `Clear unavailable job reference`.

The registration form exposes: hostname, IP address, SSH port, SSH user, SSH key
profile, machine ID, installation instance, target CA bundle path, executor
opt-in, and application access URL. **Executor installation does not authorize
Docker**; that is a later, explicit checkbox on the host page.

## One-time controller prerequisites (operator, not a browser field)

These live on the controller and are deliberately not entered in the browser:

1. `NIMBUSOPS_SSH_PROFILES_FILE` — JSON of profiles with exactly
   `identity_file`, `known_hosts`, and optional `ca_bundle`. Keys stay on the
   controller. Only Ed25519 key auth is used: no passwords, no keyboard
   interactive, no agent forwarding, no arbitrary forwarding. Host keys must
   already be pinned in `known_hosts` (`StrictHostKeyChecking=yes`).
2. `NIMBUSOPS_SSH_TARGETS_FILE` — target authorization file written by the
   product when you register; do not hand-edit it.
3. `NIMBUSOPS_PROVISIONING_ORIGIN` — the HTTPS URL the **target** uses to fetch
   the pinned agent artifact. The worker must be running. The UI shows this
   value read-only under **One-time target preparation**.
4. A reachable private network path from the target to that origin.

### What `localhost` means here

Origin, agent, and browser each have a different point of view:

| Where the text is used | What `localhost` refers to |
|---|---|
| `NIMBUSOPS_PROVISIONING_ORIGIN=https://127.0.0.1:28443` | The machine running the SSH forward endpoint as seen **from the target** during install |
| `http://127.0.0.1:53077/` in Application access URL | **This Windows browser** (via the local forward to the guest's port 18080) |
| In-guest `http://localhost:<port>/` | The target itself |

A Windows loopback URL is **not** reachable from an Azure VM. For the Azure
VM, the controller-owned reverse forward below makes the origin available on
the target's own `127.0.0.1`.

## One-time target prerequisites

- Ubuntu 24.04, Debian 12 or Debian 13 amd64 with systemd and `cat /etc/machine-id` (32 hex chars).
- A dedicated SSH user whose key is installed by the operator and whose host
  key is pinned in the controller `known_hosts`.
- Non-interactive sudo (`sudo -n`) for the pinned installer. The product does
  **not** add `NOPASSWD: ALL` or a broad root shell.
- If the origin uses a private CA, install that **public** CA PEM on the target
  and enter its absolute path in the form. TLS verification remains on.

### Install the target CA (one short sudo command)

Transfer only the public PEM to the target, then run:

```bash
sudo bash /path/to/install-target-ca.sh /tmp/nimbusops-origin-ca.pem /etc/nimbusops-az01-ca.pem
```

The reusable script is
`scripts/onboarding/install-target-ca.sh`. It refuses symlinks, traversal,
leaf-only PEMs, unknown overwrites, and non-root parents; it installs
root-owned `0644` and prints the SHA-256. It does not touch system trust or
sudoers.

### Make the origin reachable from the Azure VM (private, loopback-only)

From this Windows controller:

```powershell
powershell -File scripts\onboarding\reverse-origin.ps1 -Alias david-azure -RemotePort 28443 -LocalPort 28443 -CaBundle /etc/nimbusops-az01-ca.pem -Action start
```

Use `-Action status` to inspect, `-Action stop` to remove. The script uses the
existing SSH config alias and pinned `known_hosts`, binds only
`127.0.0.1:28443` on the target (`GatewayPorts=no`), rejects aliases that
already declare forwardings, disables password/agent auth, and verifies HTTPS
health with `--cacert` — never `-k`. It performs no enrollment.

## Example values

### Existing local Ubuntu rehearsal host (already onboarded — do not re-register)

| Field | Value |
|---|---|
| Hostname | `ubuntuserver` |
| IP address | `192.168.56.107` |
| SSH port | `22` |
| SSH user | `ubuntuserver` |
| Machine ID | `aad2ec2ba41a4093ba48bf984d1d9f2d` |
| Instance | `demo` |
| Executor | checked (Docker later, separately) |
| App URL | `http://127.0.0.1:53077/` |

### Existing Azure VM (fresh Add Server trial)

Read-only inspection already confirmed: hostname `vm-david-az-01`, machine ID
`231680d3f6714cde918a028a8f636df5`, Ubuntu 24.04 amd64, user `david`, SSH
alias `david-azure` → `100.67.90.104:22`, pinned ED25519 host key
`SHA256:awLG/5VNmXtC/9bdlgWyCIB7TX+sHvhuimrG7jTe1bg`.

| Field | Value |
|---|---|
| Hostname | `vm-david-az-01` |
| IP address | `100.67.90.104` |
| SSH port | `22` |
| SSH user | `david` |
| SSH key profile | the profile backed by `~/.ssh/ssh-davidlab-azure.pem` |
| Machine ID | `231680d3f6714cde918a028a8f636df5` |
| Installation instance | `az01` — **required**, because a telemetry-only `nimbusops-agent.service` already runs on this VM |
| Target CA bundle path | the path installed above, e.g. `/etc/nimbusops-az01-ca.pem` |
| Executor | leave unchecked for now; Docker is not installed yet |
| App URL | leave blank until a browser-reachable forward exists |

An existing NimbusOps agent on this VM must be preserved. The `az01` instance
namespaces the new unit, state directory, and identity; never reuse the
default identity or re-register the existing one.

Controller-side change **already applied** (operator-owned config only; no
enrollment, target mutation, or sudo command):

- SSH profile `david-azure` added to the operator profile file, using only the
  existing key/known_hosts paths. `GET /profiles` and the host-key endpoint now
  return the pinned fingerprint above; no key content is exposed.

Files staged on the Azure VM but **not yet applied there** (read-only inspection
and strict SCP transfer only; no enrollment, no sudo command executed):

- Public origin CA staged at `/tmp/nimbusops-origin-ca.pem`, SHA-256
  `ebbb4bb6929e7cf1e1342fd7fba24544165a36567b0f5ebeb06af6c740088e22`,
  verified `CA:TRUE`.
- CA installer staged at `/home/david/nimbusops-install-target-ca.sh`, SHA-256
  `00e1defcc7c694cb34b877ac1bde4b89fe03cf38a3c5ec5fa5c7eef79e04a09d`,
  `bash -n` passed. Its destination validation is regression-tested by
  `scripts/onboarding/test-install-target-ca.sh`; PowerShell helpers are checked
  by `scripts/onboarding/test-reverse-origin.ps1`.

**Your one short sudo command on the VM** (this is the only privileged target
preparation you need to run yourself):

```bash
sudo bash /home/david/nimbusops-install-target-ca.sh /tmp/nimbusops-origin-ca.pem /etc/nimbusops-az01-ca.pem
```

After it prints `INSTALLED`, start the private reverse origin from this
controller, then continue with the click-through below:

```powershell
powershell -File scripts\onboarding\reverse-origin.ps1 -Alias david-azure -RemotePort 28443 -LocalPort 28443 -CaBundle /etc/nimbusops-az01-ca.pem -Action start
```

## Click-through

1. Open <http://127.0.0.1:53076/> and sign in as ADMIN.
2. **Servers → Add Server → Automatic Setup**.
3. Expand **One-time target preparation**: confirm the origin, SSH policy,
   pinned artifact, and prerequisites.
4. Fill the fields from the table above. Press **Check pinned host key** and
   confirm the fingerprint through an independent channel before continuing.
5. Press **Add server**. Then **Read-only preflight** and review facts/changes.
6. Tick **I authorize these changes on this target.** and press
   **Confirm installation**.
7. Watch the job to a terminal state. Use **Refresh job status** if polling is
   interrupted; do not press Confirm twice.
8. On success, open the host and verify `ONLINE`, a fresh heartbeat, and fresh
   CPU/memory/disk telemetry. Docker remains off until you explicitly enable
   it on the host page.

## Failure → next action

| Cause / code | Meaning | Next action |
|---|---|---|
| `SSH_PROFILE_NOT_CONFIGURED`, `SSH_PROFILES_INVALID` | No valid key profile | Operator adds `identity_file` + `known_hosts` to the controller profile file; no passwords |
| `HOST_KEY_NOT_PINNED`, `SSH_PREFLIGHT_UNAVAILABLE`, `SSH_PREFLIGHT_REJECTED`, `PREFLIGHT_REJECTED` | Host key/machine/OS/identity not proven | Verify fingerprint out of band, pin the exact key, recheck machine ID and clean identity; never accept a new fingerprint automatically |
| `TARGET_ALREADY_REGISTERED`, `EXISTING_IDENTITY_OR_BINDING` | Identity already owned | Inspect existing target/host in Servers and Setup History; do not re-enroll; use a new instance only for a distinct installation |
| `TARGET_REGISTRATION_NOT_CONFIGURED`, `TARGET_POLICY_INVALID`, `TARGET_POLICY_NOT_WRITABLE` | Controller policy missing/unwritable | Operator configures the two provisioning env files and reloads; no DB edit |
| Backend unreachable or CA wrong (TLS error, not a typed code) | Target cannot reach origin or does not trust its CA | Check the reverse forward `status`, origin URL, and target CA path; keep verification enabled, never use `-k` |
| `UNSAFE_RETRY_REQUIRES_RECONCILIATION`, `UNSAFE_RECONCILIATION`, `INSTALLER_EXIT_NOT_PROVEN`, `VERIFIED_CLEANUP_REQUIRED`, `INSTALLER_OR_WORKER_ACTIVE` | Interrupt with no authoritative exit | Do not reinstall/re-enroll. Use Reconcile only when `reconciliation_allowed=true`; otherwise wait or investigate read-only |

## Boundaries and known limits

- No Azure resource creation, no public listeners, no broad sudo grant, no
  TLS/SSH bypass, no database edits, no push/merge.
- The demo Ubuntu host and its Nginx deployment remain running.
- Docker/deployment on the Azure VM is deliberately deferred.
- The Azure VM had not yet been enrolled at the time this guide was written;
  the user must register and confirm in the dashboard. Therefore **self-service
  is not claimed complete until the user repeats the flow and sees a fresh
  ONLINE host with real telemetry**.
- Separately observed and intentionally not changed here: a stale card status
  can remain visible after operations, and a repeated Deploy can create a
  duplicate application row. Both remain noted for a later focused fix.
