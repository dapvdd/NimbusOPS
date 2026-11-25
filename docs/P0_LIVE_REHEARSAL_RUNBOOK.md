# P0 live rehearsal — operator-run prerequisites

Scope: local Ubuntu VM `192.168.56.107` (`ubuntuserver`, hostname `ubuntuserver`,
machine ID `aad2ec2ba41a4093ba48bf984d1d9f2d`). Register with installation
instance `demo` and executor opt-in only for this rehearsal. Do not touch the
historical agent service, state or Docker socket permissions. No password,
private key or token belongs in chat or git.

Code under test: commit `fb24cd1`, branch `integration/full-mvp-rc`.
(`dce4386` added the self-service P0 flow; `fb24cd1` added the opt-in narrow
runner. Default behaviour remains `sudo -n`.)

## 1. Verified starting state (re-check before running the block)

Checked over operator SSH on 2026-11-25:

- `/etc/sudoers.d/98-nimbusops-global-timestamp`: **absent**.
- `/etc/sudoers.d/99-nimbusops-p0-rehearsal`: **absent**.
- `/usr/local/sbin/nimbusops-p0`: **absent**.
- `/usr/local/sbin/nimbusops-fullmvp-20261123-install`: present, `root:root 700`,
  no sudoers rule. **Do not modify or use.**
- `sudo -n` still requires a password.
- `nimbusops-agent` (historical): `active`; `/opt/nimbusops-agent`: `root:root
  755`. Leave untouched.
- `nimbusops-agent-demo`: inactive; `/var/lib/nimbusops-agent-demo`,
  `/opt/nimbusops-agent-demo`, and its systemd unit are absent.
- `docker` group is `docker:x:110:`; `ubuntuserver` is **not** a member. No
  change to socket/group permissions is needed — the pinned installer adds the
  dedicated `nimbusops-agent-demo` service user to the group.
- From the VM, `https://127.0.0.1:28443/api/v1/health` returns 200 and the
  pinned artifact hashes to
  `0598a5472e8fcf33ab05805921a3eb18cc57294d51ef63ca1664d401021744a0`.

If `98-nimbusops-global-timestamp` is present when you run the block, the
block prints its owner/mode/content and stops; it is never deleted
automatically.

## 2. VM — one privileged block (run once, in a terminal where sudo works)

The grant is a single absolute path. There is **no** `NOPASSWD: ALL`, no
`Defaults timestamp_type=global`, and no grant for `bash` or `test`.

The only privileged argv the product sends are:

- `/usr/local/sbin/nimbusops-p0 test -e /var/lib/nimbusops-agent-demo/agent.json`
- `/usr/local/sbin/nimbusops-p0 test ! -e /var/lib/nimbusops-agent-demo/agent.json`
- `/usr/local/sbin/nimbusops-p0 test ! -e /etc/systemd/system/nimbusops-agent-demo.service`
- `/usr/local/sbin/nimbusops-p0 bash -c '<4454-byte pinned script>'`

The pinned script is the **entire** privileged installation path. It contains
`flock`, `test`, `curl`, `sha256sum`, `tar`, `python3`, `bash install.sh`,
`useradd`, `usermod -aG docker nimbusops-agent-demo`, `mkdir`, `chown`, `chmod`,
and `systemctl` calls inside `install.sh`. All of those execute inside the one
hash-validated root shell, so **no extra sudoers entries are required**. The
helper accepts no other script body: SHA-256 must equal
`ee8a0ac41da98546ecb07addc8006050dd59920898bc7bb77f6dd28e1c843640`.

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

# 1) Root-owned runner: status | test | bash(hash-pinned) | revoke only.
sudo tee /usr/local/sbin/nimbusops-p0 >/dev/null <<'HELPER'
#!/usr/bin/env bash
set -euo pipefail
umask 077
PIN="ee8a0ac41da98546ecb07addc8006050dd59920898bc7bb77f6dd28e1c843640"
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

# 2) The only NOPASSWD rule: this one helper path.
printf '%s\n' '# P0 rehearsal only; revoked by nimbusops-p0-cleanup.' 'ubuntuserver ALL=(root) NOPASSWD: /usr/local/sbin/nimbusops-p0' | sudo tee /etc/sudoers.d/99-nimbusops-p0-rehearsal >/dev/null
sudo chown root:root /etc/sudoers.d/99-nimbusops-p0-rehearsal
sudo chmod 0440 /etc/sudoers.d/99-nimbusops-p0-rehearsal

# 3) Validation and positive proof.
sudo visudo -cf /etc/sudoers.d/99-nimbusops-p0-rehearsal
sudo visudo -c
sudo -n /usr/local/sbin/nimbusops-p0 status
sudo -n -l -U ubuntuserver | grep -F nimbusops-p0
stat -c '%U:%G %a %n' /usr/local/sbin/nimbusops-p0 /etc/sudoers.d/99-nimbusops-p0-rehearsal /usr/local/sbin/nimbusops-fullmvp-20261123-install
[ "$(stat -c '%U:%G %a' /usr/local/sbin/nimbusops-fullmvp-20261123-install)" = "$before_legacy" ] && echo LEGACY_HELPER_UNCHANGED

# 4) Cleanup installed now, executed after the rehearsal.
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

After the rehearsal run `sudo /usr/local/sbin/nimbusops-p0-cleanup`. Expected
tail: `REVOCATION_CONFIRMED_NO_NOPASSWD`, `REVOCATION_CONFIRMED`. The cleanup
script itself has no sudoers grant and is inert afterwards.

## 3. Controller facts (already applied)

Identify a backend by command line + cwd + listener, never by an old PID. The
P0 process was identified as `-m uvicorn backend.app.main:app --host
127.0.0.1 --port 53075`, cwd `...\nimbusops-ubuntu-p0-0xk_lcve`, and was
restarted as PID 30652 with:

- `NIMBUSOPS_SSH_PROFILES_FILE=C:\tmp\nimbusops-p0\ssh-profiles.json`
- `NIMBUSOPS_SSH_TARGETS_FILE=C:\tmp\nimbusops-p0\ssh-targets.json`
- `NIMBUSOPS_PROVISIONING_ORIGIN=https://127.0.0.1:28443`
- `NIMBUSOPS_PRIVILEGED_RUNNER=/usr/local/sbin/nimbusops-p0`

Worker PID 5500 runs with the same env. Vite remains on `53076`.

Loopback-only HTTPS origin `https://127.0.0.1:28443` serves `/releases` and
proxies `/api`. Recreate on the controller with `python C:\tmp\nimbusops-p0\proxy.py`.

Two SSH forwards must be alive:

```bash
ssh -F none -N -T -i C:\Users\user\.ssh\nimbusops-acceptance -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=C:\Users\user\.ssh\known_hosts -o ExitOnForwardFailure=yes -R 127.0.0.1:28443:127.0.0.1:28443 ubuntuserver@192.168.56.107
ssh -F none -N -T -i C:\Users\user\.ssh\nimbusops-acceptance -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=C:\Users\user\.ssh\known_hosts -o ExitOnForwardFailure=yes -L 127.0.0.1:53077:127.0.0.1:18080 ubuntuserver@192.168.56.107
```

The app runs on the VM at `127.0.0.1:18080` (guest loopback). From the Windows
browser use `http://127.0.0.1:53077/`; a guest-side `curl localhost:18080` is
**not** evidence that the Windows browser can open it.

## 4. Rehearsal order and evidence

1. Register target as ADMIN: hostname `ubuntuserver`, address
   `192.168.56.107`, port 22, user `ubuntuserver`, profile `ubuntu-p0`, machine
   ID above, instance `demo`, executor opt-in, `app_access_url=http://127.0.0.1:53077/`.
2. Add Server → Automatic Setup: read-only preflight, then explicit confirm.
3. Provision; wait for fresh heartbeat **and** telemetry.
4. Deploy pinned Nginx: operation reaches a terminal success state, container
   `RUNNING`, `HTTP status: 200`, app URL opens from the Windows browser.
5. Stop → Start once.
6. One targeted recovery: stop the HTTPS origin before confirm so the
   installer download fails, then restore it and use “Reconcile this failed
   installation” only if `reconciliation_allowed=true`, then retry via UI.
7. Record job/host/operation IDs, all `NIMBUSOPS/1` lines, artifact SHA,
   container ID/digest, HTTP result and screenshots. Label live results
   separately from automated test results.

## 5. Repeating it yourself from the dashboard

One-time admin prerequisite: the operator-owned SSH profile and target
authorization JSON must exist on the controller, the provisioning origin and
worker must run, and the narrow helper must be installed on the target. No DB
edits, synthetic tokens or queue injection are used.

Then, as ADMIN: **Targets → Add Server** → fill the fields above → **Automatic
Setup** → **Run preflight** → **Confirm and provision** → wait for telemetry →
**Deploy Nginx** → **Stop** / **Start**. Use **Reconcile** only on a failed
installation when the API reports `reconciliation_allowed=true`.

Azure remains out of scope until a real endpoint, port, username, auth method
and installation permission are provided. No push/merge, no new VM search, no
fresh-host acceptance and no billable resources.
