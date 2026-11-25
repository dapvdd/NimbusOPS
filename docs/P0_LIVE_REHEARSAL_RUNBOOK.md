# P0 live rehearsal — operator-run prerequisites

Scope: local Ubuntu VM `192.168.56.107` (`ubuntuserver`, hostname `ubuntuserver`,
machine ID `aad2ec2ba41a4093ba48bf984d1d9f2d`). Do **not** reuse historical agent
paths: register with installation instance `demo` and executor opt-in only for
the rehearsal. No password, private key or token belongs in chat or git.

Code under test: commit `dce4386`, branch `integration/full-mvp-rc`.

## 1. VM — privileged step (choose A, fall back to B)

### A. Time-bounded sudo authentication (recommended)

On a VM terminal where you can type the password:

```bash
printf 'Defaults timestamp_type=global\n' | sudo tee /etc/sudoers.d/98-nimbusops-global-timestamp >/dev/null
sudo chmod 0440 /etc/sudoers.d/98-nimbusops-global-timestamp
sudo visudo -c
sudo -v
```

Then tell me "sudo ready" and start the rehearsal promptly (Ubuntu default
timestamp window is ~15 minutes). This avoids a persistent passwordless grant.

Cleanup after rehearsal:

```bash
sudo rm -f /etc/sudoers.d/98-nimbusops-global-timestamp
```

### B. Fallback only if A does not work in a fresh SSH session

`sudo -n bash -c …` is a root shell, so this is effectively temporary full-root
access for `ubuntuserver`. Use only for the rehearsal window.

```bash
printf 'ubuntuserver ALL=(root) NOPASSWD: /usr/bin/test, /bin/test, /usr/bin/bash, /bin/bash\n' | sudo tee /etc/sudoers.d/99-nimbusops-rehearsal >/dev/null
sudo chmod 0440 /etc/sudoers.d/99-nimbusops-rehearsal
sudo visudo -c
```

Cleanup immediately afterwards:

```bash
sudo rm -f /etc/sudoers.d/99-nimbusops-rehearsal
```

## 2. VM — read-only identity check (paste output back, no secrets)

```bash
cat /etc/machine-id
. /etc/os-release; echo "$ID $VERSION_ID $(uname -m)"
id ubuntuserver
ls -l /var/lib/nimbusops-agent/agent.json /etc/systemd/system/nimbusops-agent.service 2>/dev/null || true
```

Expected: `aad2ec2ba41a4093ba48bf984d1d9f2d`, `ubuntu 24.04 x86_64`, and the
historical agent files/service may exist — the rehearsal must not alter them.

## 3. Controller — operator-owned SSH profile (paths only, no key content here)

The controller runs on Windows; the target validator requires an absolute
POSIX-looking path. Place the key and known_hosts under `C:\tmp\` and reference
them as `/tmp/...` (Python on Windows resolves `/tmp/x` to `C:\tmp\x`).

Create an operator-owned JSON file, for example `C:\tmp\nimbusops-ssh-profiles.json`:

```json
{
  "ubuntu": {
    "identity_file": "/tmp/nimbusops-ubuntu.key",
    "known_hosts": "/tmp/nimbusops-known_hosts"
  }
}
```

Set the backend environment before restart:

- `NIMBUSOPS_SSH_PROFILES_FILE=C:\tmp\nimbusops-ssh-profiles.json`
- `NIMBUSOPS_SSH_TARGETS_FILE=C:\tmp\nimbusops-ssh-targets.json`

The browser will never see these paths; `GET /profiles` returns only profile IDs.

## 4. Controller — restart to load the new commit

The listening backend is PID 132 (`uvicorn … --port 53075`) and has no reload
flag. After steps 1–3, confirm and I will restart that process with the same
command so `dce4386` is actually served. The Vite process (PID 28412, port
53076) hot-reloads the frontend already.

## 5. Optional F13 access URL

The earlier forward `127.0.0.1:53077 → VM 127.0.0.1:18080` is not currently
listening. To make the dashboard link clickable from Windows, re-establish an
approved SSH local forward, then register the target with application access
URL `http://127.0.0.1:53077/`. Leaving it blank keeps the honest in-guest URL.

## 6. Rehearsal order and evidence to collect

1. Add server: hostname `ubuntuserver`, address `192.168.56.107`, user
   `ubuntuserver`, profile `ubuntu`, machine ID above, instance `demo`,
   executor mode checked, optional access URL as above.
2. Read-only preflight → confirm changes explicitly.
3. Provision → wait for fresh heartbeat **and** telemetry in dashboard.
4. Deploy pinned Nginx (`nginx-demo`) → confirm executor admission.
5. Record operation ID, container name/digest, container state `RUNNING`,
   exact `HTTP status: 200`, and the app URL response from the browser.
6. Stop/start once, then exercise one recoverable failure path.
7. Cleanup: remove sudoers drop-in, stop the demo container, remove the test
   target registration, and leave historical agent service/state untouched.

Azure remains out of scope until a real endpoint, port, username, auth method
and installation permission are provided.
