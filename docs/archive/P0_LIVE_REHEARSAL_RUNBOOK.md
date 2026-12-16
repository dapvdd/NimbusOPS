# P0 live rehearsal — operator-run prerequisites

Scope: local Ubuntu VM `192.168.56.107` (`ubuntuserver`, hostname
`ubuntuserver`, machine ID `aad2ec2ba41a4093ba48bf984d1d9f2d`). Register with
installation instance `demo` and executor opt-in for this rehearsal only.
Never alter the historical agent service, state, CA bundle or Docker socket
permissions. No password, private key or token belongs in chat or git.

Code under test: commit `fb24cd1`, branch `integration/full-mvp-rc`.
Local doc commit follows this update. No push/merge.

## 1. Review of the pinned root script (not just the hash)

The product generator `install_script()` was re-run against the exact rehearsal
target (origin `https://127.0.0.1:28443`, instance `demo`, `agent_mode=executor`,
hostname `ubuntuserver`). Results:

- Artifact: `847343` bytes, SHA-256
  `0598a5472e8fcf33ab05805921a3eb18cc57294d51ef63ca1664d401021744a0`, equal to
  `AGENT_SHA256`; members include `install.sh`, `prepare-ca.py`, agent package,
  `requirements.lock` and pinned wheels.
- CA: self-signed `CN=127.0.0.1`, SAN IP `127.0.0.1`, valid 2026-11-25T07:49Z to
  2026-11-27T07:54Z, public key matches `server.key`, local PEM SHA-256
  `76a6b5ca323495e6877067f0dbf9912aa1cc3aab99543e7b4058eae0ffc5224c`, equal to
  the copy on the VM.
- With `ca_bundle` set, the script was `4454` bytes / `ee8a0ac4…3640`. Source
  review found a real isolation defect: `namespace_installer()` rewrites
  `install.sh` paths to `-demo`, but the artifact's `prepare-ca.py` keeps
  `CONFIG_DIR=/etc/nimbusops-agent`. The installer would then persist the CA to
  the **historical** `/etc/nimbusops-agent/ca-bundle.pem` (currently present,
  `root:root 644`) while the demo unit expects
  `/etc/nimbusops-agent-demo/ca-bundle.pem`, so it would both touch historical
  state and fail `test -r`.
- Therefore the rehearsal profile deliberately omits `ca_bundle`. The operator
  installs the public CA into the VM system trust store instead (reversible).
  The product script is then `4355` bytes with SHA-256
  `a013624bf480d1a8193865a24923bd8b80386b5cf700982293317eb965f01a26`, the value
  pinned in the helper. No product source or artifact is patched.
- Effective installer paths are isolated: user/group `nimbusops-agent-demo`,
  `/var/lib/nimbusops-agent-demo`, `/opt/nimbusops-agent-demo`,
  `/etc/systemd/system/nimbusops-agent-demo.service`,
  `/run/nimbusops-agent-install-demo.lock`, `/dev/shm/nimbusops-bootstrap.*`.
  Zero bare `nimbusops-agent` references remain in the effective installer.
  Historical `/var/lib/nimbusops-agent/agent.json` is absent,
  `/opt/nimbusops-agent` is `root:root 755`, service `nimbusops-agent` is active;
  all are left untouched.
- Privileged operations inside the one pinned root script: `flock`, `test`,
  `curl`, `sha256sum --check`, `tar`, `python3 -c`, `bash install.sh`,
  `apt-get update/install` (no-op when present), `useradd`, `usermod -aG docker
  nimbusops-agent-demo`, `install -d`, `cp`, `chmod`, `chown`, `runuser`,
  `systemctl daemon-reload/enable`, and CA trust via system store. All execute
  inside the single hash-validated root shell; no extra sudoers grant is needed.

## 2. Verified starting state before the block

- `98-nimbusops-global-timestamp`: absent. `99-nimbusops-p0-rehearsal`: absent.
  `/usr/local/sbin/nimbusops-p0`: absent.
- `/usr/local/sbin/nimbusops-fullmvp-20261123-install`: `root:root 700`, no
  sudoers rule, never touched.
- `sudo -n` still asks for a password.
- `docker` group is `docker:x:110:`; `ubuntuserver` is not a member. The pinned
  installer adds only the dedicated demo service user.
- From the VM, origin health returns 200; artifact hash matches above.

## 3. VM — one final block (run once, in a terminal where sudo works)

The only NOPASSWD rule is the absolute helper path. No `timestamp_type=global`,
no `NOPASSWD: ALL`, no grant for `bash`/`test`. The sudoers candidate is
validated with `visudo -cf` **before** being installed. Teardown and revocation
scripts are installed now but run later.

```bash
set -eu

# Guard: never clobber a prior or legacy configuration.
if [ -e /etc/sudoers.d/98-nimbusops-global-timestamp ]; then
  echo "FOUND_LEGACY_GLOBAL_TIMESTAMP — not removed automatically"
  stat -c '%U:%G %a %n' /etc/sudoers.d/98-nimbusops-global-timestamp
  cat /etc/sudoers.d/98-nimbusops-global-timestamp
  exit 1
fi
for f in /usr/local/sbin/nimbusops-p0 /etc/sudoers.d/99-nimbusops-p0-rehearsal; do
  [ ! -e "$f" ] || { echo "ALREADY_PRESENT $f"; exit 1; }
done
before_legacy=$(stat -c '%U:%G %a' /usr/local/sbin/nimbusops-fullmvp-20261123-install)
before_historical_ca=$(sha256sum /etc/nimbusops-agent/ca-bundle.pem | cut -d' ' -f1)
echo "HISTORICAL_CA_BEFORE=$before_historical_ca"

# 0) Admin prep: trust the rehearsal CA system-wide so the product installer
#    needs no --ca-bundle (its helper would otherwise write the HISTORICAL
#    /etc/nimbusops-agent/ca-bundle.pem). Fully reversible in teardown.
sudo install -o root -g root -m 0644 /home/ubuntuserver/nimbusops-p0-ca.pem /usr/local/share/ca-certificates/nimbusops-p0.crt
sudo update-ca-certificates
stat -c '%U:%G %a %n' /usr/local/share/ca-certificates/nimbusops-p0.crt
curl --fail --silent --show-error https://127.0.0.1:28443/api/v1/health
echo SYSTEM_CA_TRUST_OK
[ "$(sha256sum /etc/nimbusops-agent/ca-bundle.pem | cut -d' ' -f1)" = "$before_historical_ca" ] && echo HISTORICAL_CA_UNCHANGED

# 1) Root-owned runner: status | test | bash(hash-pinned) | revoke only.
sudo tee /usr/local/sbin/nimbusops-p0 >/dev/null <<'HELPER'
#!/usr/bin/env bash
set -euo pipefail
umask 077
PIN="a013624bf480d1a8193865a24923bd8b80386b5cf700982293317eb965f01a26"
STATE=/var/lib/nimbusops-agent-demo/agent.json
UNIT=/etc/systemd/system/nimbusops-agent-demo.service
deny() { printf 'NIMBUSOPS_P0_DENIED %s\n' "$1" >&2; exit 2; }
case "${1-}" in
  status)
    [ "$#" -eq 1 ] || deny status-arguments
    printf 'NIMBUSOPS_P0 status=ACTIVE script_sha256=%s state=%s unit=%s\n' "$PIN" "$STATE" "$UNIT"
    ;;
  test)
    if [ "$#" -eq 3 ]; then op=$2; path=$3
    elif [ "$#" -eq 4 ] && [ "$2" = '!' ]; then op="!$3"; path=$4
    else deny test-arguments; fi
    case "$path" in "$STATE"|"$UNIT") ;; *) deny test-path ;; esac
    case "$op" in
      -e) /usr/bin/test -e "$path" ;;
      '!-e') /usr/bin/test ! -e "$path" ;;
      *) deny test-operator ;;
    esac
    ;;
  bash)
    [ "$#" -eq 3 ] && [ "$2" = '-c' ] || deny bash-arguments
    got=$(printf '%s' "$3" | /usr/bin/sha256sum | /usr/bin/cut -d' ' -f1)
    [ "$got" = "$PIN" ] || deny script-hash-mismatch
    exec /usr/bin/bash -c "$3"
    ;;
  revoke)
    [ "$#" -eq 1 ] || deny revoke-arguments
    /bin/rm -f /etc/sudoers.d/99-nimbusops-p0-rehearsal /usr/local/sbin/nimbusops-p0
    printf 'NIMBUSOPS_P0 revoked\n'
    ;;
  *) deny unknown-action ;;
esac
HELPER
sudo chown root:root /usr/local/sbin/nimbusops-p0
sudo chmod 0755 /usr/local/sbin/nimbusops-p0

# 2) Validate the sudoers CANDIDATE before installing it.
cand=$(mktemp /dev/shm/nimbusops-p0-sudoers.XXXXXX)
printf '%s\n' '# P0 rehearsal only; revoked by nimbusops-p0-cleanup.' 'ubuntuserver ALL=(root) NOPASSWD: /usr/local/sbin/nimbusops-p0' > "$cand"
sudo visudo -cf "$cand"
sudo install -o root -g root -m 0440 "$cand" /etc/sudoers.d/99-nimbusops-p0-rehearsal
rm -f "$cand"
sudo visudo -cf /etc/sudoers.d/99-nimbusops-p0-rehearsal
sudo visudo -c

# 3) Positive proof.
sudo -n /usr/local/sbin/nimbusops-p0 status
sudo -n -l -U ubuntuserver | grep -F nimbusops-p0
stat -c '%U:%G %a %n' /usr/local/sbin/nimbusops-p0 /etc/sudoers.d/99-nimbusops-p0-rehearsal /usr/local/sbin/nimbusops-fullmvp-20261123-install
[ "$(stat -c '%U:%G %a' /usr/local/sbin/nimbusops-fullmvp-20261123-install)" = "$before_legacy" ] && echo LEGACY_HELPER_UNCHANGED

# 4) Targeted demo teardown, installed now, RUN ONLY AFTER you have tried the
#    dashboard yourself. It preserves evidence and removes only owned resources.
sudo tee /usr/local/sbin/nimbusops-p0-teardown >/dev/null <<'TEARDOWN'
#!/usr/bin/env bash
set -euo pipefail
stamp=$(date -u +%Y%m%dT%H%M%SZ)
ev=/home/ubuntuserver/nimbusops-p0-evidence/$stamp
install -d -m 0700 -o ubuntuserver -g ubuntuserver "$ev"
{
  echo "captured_utc=$stamp"
  systemctl status nimbusops-agent-demo.service --no-pager 2>&1 || true
  systemctl is-enabled nimbusops-agent-demo.service 2>&1 || true
  id nimbusops-agent-demo 2>&1 || true
  getent group docker 2>&1 || true
  docker ps -a --format '{{.ID}}|{{.Names}}|{{.Status}}|{{.Image}}|{{json .Labels}}' 2>&1 || true
  for f in /var/lib/nimbusops-agent-demo/agent.json /etc/systemd/system/nimbusops-agent-demo.service /opt/nimbusops-agent-demo; do
    if [ -e "$f" ]; then stat -c '%U:%G %a %s %n' "$f"; else echo "ABSENT $f"; fi
  done
  [ -e /var/lib/nimbusops-agent-demo/agent.json ] && sha256sum /var/lib/nimbusops-agent-demo/agent.json || true
  journalctl -u nimbusops-agent-demo.service -n 200 --no-pager 2>&1 || true
} > "$ev/teardown-evidence.txt" 2>&1
chown -R ubuntuserver:ubuntuserver "$ev"

mapfile -t owned < <(docker ps -a --format '{{.Names}}|{{json .Labels}}' 2>/dev/null | awk -F'|' '$1 ~ /^nimbusops-/ && $2 ~ /"nimbusops\.managed":"true"/ && $2 ~ /nimbusops\.deployment/ {print $1}')
for c in "${owned[@]}"; do
  [ -n "$c" ] || continue
  echo "REMOVING_OWNED_CONTAINER $c"
  docker stop "$c" >/dev/null 2>&1 || true
  docker rm "$c" >/dev/null
done

systemctl disable --now nimbusops-agent-demo.service >/dev/null 2>&1 || true
rm -f /etc/systemd/system/nimbusops-agent-demo.service
systemctl daemon-reload
find /dev/shm -maxdepth 1 -name 'nimbusops-bootstrap.*' -user nimbusops-agent-demo -exec rm -rf -- {} + 2>/dev/null || true
gpasswd -d nimbusops-agent-demo docker >/dev/null 2>&1 || true
userdel nimbusops-agent-demo >/dev/null 2>&1 || true
groupdel nimbusops-agent-demo >/dev/null 2>&1 || true
rm -rf /var/lib/nimbusops-agent-demo /opt/nimbusops-agent-demo /run/nimbusops-agent-install-demo.lock
rm -f /usr/local/share/ca-certificates/nimbusops-p0.crt /home/ubuntuserver/nimbusops-p0-ca.pem
update-ca-certificates --fresh >/dev/null

for f in /var/lib/nimbusops-agent-demo /opt/nimbusops-agent-demo /etc/systemd/system/nimbusops-agent-demo.service /usr/local/share/ca-certificates/nimbusops-p0.crt; do
  [ ! -e "$f" ] || { echo "TEARDOWN_FAILED $f"; exit 1; }
done
if systemctl is-active nimbusops-agent-demo.service >/dev/null 2>&1; then echo TEARDOWN_FAILED_SERVICE; exit 1; fi
if id nimbusops-agent-demo >/dev/null 2>&1; then echo TEARDOWN_FAILED_USER; exit 1; fi
if getent group docker | grep -q nimbusops-agent-demo; then echo TEARDOWN_FAILED_DOCKER_MEMBER; exit 1; fi
if systemctl is-active nimbusops-agent.service >/dev/null 2>&1; then echo HISTORICAL_SERVICE_STILL_ACTIVE; fi
if [ -e /etc/nimbusops-agent/ca-bundle.pem ]; then echo HISTORICAL_CA_PRESERVED; fi
if [ -e /opt/nimbusops-agent ]; then echo HISTORICAL_INSTALL_PRESERVED; fi
if docker ps -a --filter label=nimbusops.managed=true --format '{{.Names}}' 2>/dev/null | grep -q .; then echo TEARDOWN_FAILED_MANAGED_CONTAINER; exit 1; fi
echo TEARDOWN_COMPLETE evidence=$ev
TEARDOWN
sudo chown root:root /usr/local/sbin/nimbusops-p0-teardown
sudo chmod 0755 /usr/local/sbin/nimbusops-p0-teardown

# 5) Revocation helper, run after teardown and after your own dashboard trial.
sudo tee /usr/local/sbin/nimbusops-p0-cleanup >/dev/null <<'CLEANUP'
#!/usr/bin/env bash
set -euo pipefail
sudo /usr/local/sbin/nimbusops-p0 revoke
sudo visudo -c
sudo -k
for f in /etc/sudoers.d/99-nimbusops-p0-rehearsal /usr/local/sbin/nimbusops-p0; do
  if [ -e "$f" ]; then echo "REVOCATION_FAILED $f"; exit 1; fi
done
if sudo -n /usr/local/sbin/nimbusops-p0 status >/dev/null 2>&1; then
  echo REVOCATION_FAILED_NOPASSWD_STILL_ACTIVE; exit 1
else
  echo REVOCATION_CONFIRMED_NO_NOPASSWD
fi
echo REVOCATION_CONFIRMED
CLEANUP
sudo chown root:root /usr/local/sbin/nimbusops-p0-cleanup
sudo chmod 0755 /usr/local/sbin/nimbusops-p0-cleanup
echo READY_FOR_P0_REHEARSAL
```

After `READY_FOR_P0_REHEARSAL`, reply `helper ready`. Expected tail includes
`SYSTEM_CA_TRUST_OK`, `HISTORICAL_CA_UNCHANGED`, `LEGACY_HELPER_UNCHANGED`, and a
single `nimbusops-p0` line from `sudo -n -l -U ubuntuserver`.

## 4. Controller facts (already applied)

Identify a backend by command line + cwd + listener, never by an old PID. The P0
process was identified as `-m uvicorn backend.app.main:app --host 127.0.0.1
--port 53075`, cwd `...\nimbusops-ubuntu-p0-0xk_lcve`; restarted as PID 30652
with `NIMBUSOPS_SSH_PROFILES_FILE=C:\tmp\nimbusops-p0\ssh-profiles.json`,
`NIMBUSOPS_SSH_TARGETS_FILE=C:\tmp\nimbusops-p0\ssh-targets.json`,
`NIMBUSOPS_PROVISIONING_ORIGIN=https://127.0.0.1:28443`. Worker PID 5500 uses
the same env. The demo target entry carries
`privileged_runner=/usr/local/sbin/nimbusops-p0`; other targets use explicit
`sudo -n`. Vite stays on 53076. `ssh-profiles.json` now has **no** `ca_bundle`.

Loopback-only HTTPS origin `https://127.0.0.1:28443` serves `/releases` and
proxies `/api`. Recreate with `python C:\tmp\nimbusops-p0\proxy.py`. Required
forwards:

```bash
ssh -F none -N -T -i C:\Users\user\.ssh\nimbusops-acceptance -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=C:\Users\user\.ssh\known_hosts -o ExitOnForwardFailure=yes -R 127.0.0.1:28443:127.0.0.1:28443 ubuntuserver@192.168.56.107
ssh -F none -N -T -i C:\Users\user\.ssh\nimbusops-acceptance -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=C:\Users\user\.ssh\known_hosts -o ExitOnForwardFailure=yes -L 127.0.0.1:53077:127.0.0.1:18080 ubuntuserver@192.168.56.107
```

The app listens on the VM at `127.0.0.1:18080` (guest loopback). In the Windows
browser use `http://127.0.0.1:53077/`. A guest-side `curl localhost:18080` is
not proof that the Windows browser can open it.

## 5. Admin preparation vs product Automatic Setup

Admin preparation (manual, one-time, reversible; labelled `ADMIN_PREP_*`):
operator SSH profile and target file, HTTPS proxy + two SSH forwards, system CA
trust, narrow root helper, worker restart. None of this is a product result.

Product Automatic Setup (labelled `PRODUCT_LIVE_*`): preflight, confirm,
provisioning install, enrollment, fresh telemetry, Deploy Nginx, terminal
operation, container RUNNING, HTTP 200, Stop/Start, targeted reconcile.

Order:

1. ADMIN: **Targets → Add Server**: hostname `ubuntuserver`, address
   `192.168.56.107`, port 22, user `ubuntuserver`, profile `ubuntu-p0`, machine
   ID above, instance `demo`, executor opt-in, `app_access_url=http://127.0.0.1:53077/`.
2. PRODUCT: **Automatic Setup → Run preflight → Confirm and provision**.
3. PRODUCT: wait for fresh heartbeat **and** telemetry, then **Deploy Nginx**.
4. PRODUCT: operation terminal success, container `RUNNING`, `HTTP status: 200`,
   app URL opened from the Windows browser.
5. PRODUCT: **Stop → Start**, then one recoverable failure and reconcile only if
   `reconciliation_allowed=true`.
6. Record job/host/operation IDs, `NIMBUSOPS/1` lines, artifact SHA, container
   ID/digest, HTTP result and screenshots. Label live results separately from
   automated test results.

## 6. Your own dashboard trial before teardown

The demo stays running until you say so. Open
`http://127.0.0.1:53076/` (or `http://127.0.0.1:53077/` for the deployed app),
log in as ADMIN, and:

1. **Targets → Add Server** — register a distinct test target only if you want
   a second one; otherwise open the existing `ubuntuserver` target.
2. **Automatic Setup → Run preflight → Confirm and provision**.
3. Wait for telemetry, then **Deployments → Nginx demo → Deploy**.
4. Click the app link; it must open `http://127.0.0.1:53077/` with HTTP 200.
5. Try **Stop** and **Start** once.

No DB edit, synthetic token or queue injection is involved.

## 7. Teardown and revocation (run only after your trial)

```bash
sudo /usr/local/sbin/nimbusops-p0-teardown
sudo /usr/local/sbin/nimbusops-p0-cleanup
```

Teardown first saves evidence under
`/home/ubuntuserver/nimbusops-p0-evidence/<UTC>/` (unit status, docker inventory,
container labels, agent.json SHA, journal — no token content). It removes only
owned resources: managed containers with prefix `nimbusops-` and labels
`nimbusops.managed=true` / `nimbusops.deployment`, the demo unit, demo user and
its docker-group membership, `/var/lib/nimbusops-agent-demo`,
`/opt/nimbusops-agent-demo`, the demo lock, temp bootstrap dirs, and our added
system CA. It does **not** remove images, the historical service,
`/etc/nimbusops-agent`, `/opt/nimbusops-agent`, or unrelated containers.
Cleanup then revokes the NOPASSWD helper and prints
`REVOCATION_CONFIRMED_NO_NOPASSWD` / `REVOCATION_CONFIRMED`.

Expected preserved markers: `HISTORICAL_SERVICE_STILL_ACTIVE`,
`HISTORICAL_CA_PRESERVED`, `HISTORICAL_INSTALL_PRESERVED`.

## 8. Repeating with the next target, without patching this helper

The rehearsal helper is deliberately single-use and revoked; it is never the
product mechanism and is never reused or edited per server. For the next target
the documented procedure is:

1. Ensure the operator-owned SSH profile JSON has `identity_file` and
   `known_hosts` (no secret reaches the browser; the API returns profile IDs).
2. Ensure `NIMBUSOPS_PROVISIONING_ORIGIN` is an HTTPS origin reachable from the
   target, and the worker is running.
3. Ensure the target has the operator's normal sudo mechanism available to the
   product's default `sudo -n` calls — a one-time admin condition on that host,
   not a helper patch.
4. In the dashboard: **Targets → Add Server** with a unique machine ID/hostname/
   address and instance, then **Automatic Setup → preflight → confirm →
   provision → deploy**.

No database edits, no fabricated tokens, no queue injection, no agent patch.
Azure remains out of scope until a real endpoint, port, username, auth method
and installation permission are provided; no billable resources.

### 8.1 Opt-in zero-touch transport (flags)

Registration can prepare transport and preflight without weakening the approval
or host-key gates. All three flags are off unless set on the backend process:

| Variable | Effect |
|---|---|
| `NIMBUSOPS_PROBE_CA_FILE` | Absolute path to the public controller CA PEM. Copied to the SSH user's `~/.nimbusops-ca.pem` with strict `scp` + SHA-256 verification; the tunnel probe uses `curl --cacert`. No sudo, no system trust change. |
| `NIMBUSOPS_TUNNELS_ENABLED=1` | Writes `tunnel-specs.json` beside `NIMBUSOPS_SSH_TARGETS_FILE` and starts only the new target's reverse tunnel through `scripts/p0/tunnels.ps1 -Action start -Name <name>`. Builtin tunnel names cannot be overridden. |
| `NIMBUSOPS_AUTO_PREFLIGHT=1` | Runs the same read-only preflight after registration and stores a normal approval plan; `GET /targets/{id}/readiness` returns transport + plan. The operator still reviews and confirms. |

`GET /targets/{id}/runner` reports hash-pin drift read-only. It never rewrites
the root-owned runner: a stale pin is surfaced as `RUNNER_PINS_STALE` and must
be remediated through the approved provisioning upgrade, not by bypassing the
pin. Host-key verification remains `StrictHostKeyChecking=yes` against the
operator's `known_hosts`; registration never fetches or accepts a new key.
