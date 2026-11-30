# P0 Windows SSH tunnels

> **Draft: use `status` only.** `stop` still has a process-ID reuse race, and
> `start` does not yet prove that a newly launched SSH process owns the reverse
> forward. The commands below document the intended interface, not approval to
> run those actions against the live rehearsal.

Run from a Windows PowerShell terminal on the approved controller. The default
action is **status**. This script does not configure keys, trust, firewall rules,
VM services, or the HTTPS proxy.

```powershell
powershell -NoProfile -File scripts/p0/tunnels.ps1
powershell -NoProfile -File scripts/p0/tunnels.ps1 -Action status
powershell -NoProfile -File scripts/p0/tunnels.ps1 -Action start
powershell -NoProfile -File scripts/p0/tunnels.ps1 -Action stop
```

## Fixed approved connections

Both use `C:\Windows\System32\OpenSSH\ssh.exe`, SSH port 22, destination
`ubuntuserver@192.168.56.107`, key
`C:\Users\user\.ssh\nimbusops-acceptance`, and known-hosts file
`C:\Users\user\.ssh\known_hosts`. Arguments preserve the approved
`C:\tmp\nimbusops-p0\ensure_tunnels.ps1` policy, including batch mode, explicit
identity, strict host-key checking, no password/agent authentication, keepalives,
and `ExitOnForwardFailure=yes`.

| Name | Forward | Purpose |
| --- | --- | --- |
| reverse-28443 | `-R 127.0.0.1:28443:127.0.0.1:28443` | VM loopback reaches controller HTTPS proxy |
| local-53077 | `-L 127.0.0.1:53077:127.0.0.1:18080` | Windows browser reaches guest application |

The application access URL is `http://127.0.0.1:53077/`; the dashboard remains
`http://127.0.0.1:53076/`. A local listening socket proves forwarding readiness,
not that Nginx is deployed or responding. Verify browser HTTP separately.

## Ownership and readiness

- Exact executable path and token-for-token SSH arguments (including key,
  destination, forward and options) identify managed processes. Quoted tokens
  are accepted; changed, additional, or reordered arguments are not adopted.
- `status` inspects Windows listeners/processes. For a single matching reverse
  tunnel, it runs a bounded **read-only** SSH probe: inspect the guest's loopback
  port 28443 with `ss`, then `curl` the HTTPS `/api/v1/health` endpoint using normal
  certificate verification. The JSON must report `status: ok`. The probe neither
  changes VM configuration nor opens another forward.
- `start` reuses an already healthy exact match. An unhealthy or duplicate match
  is an error, not permission to create another tunnel. An unknown local listener
  is left untouched. An occupied reverse port is rejected by SSH's forward
  admission check; its owner is never terminated.
- New tunnels use detached, hidden `Start-Process` launches. Readiness is bounded
  by a 30-second polling deadline plus at most one 12-second in-flight reverse
  health probe. Early SSH exit fails immediately. Failure cleans up only that
  newly launched process; a previously healthy tunnel stays up if the next fails.
- `stop` stops only exact matches and rechecks process creation time and command
  before termination. Unknown processes and listeners remain untouched. No PID
  file is trusted. Existing exact matches from the original helper are managed.
- A named local mutex prevents concurrent commands from this script. Do not run
  the old helper concurrently; it does not participate in this lock.

Start logs use unique timestamp/GUID filenames under
`C:\tmp\nimbusops-p0\tunnel-logs`. No secret values are printed or supplied on the
command line; SSH can record operational host/user/error metadata. Read-only
probe logs are unique temporary files and removed after checking. No debug
verbosity is enabled. Keep failed-start logs for diagnosis.

If reverse readiness fails, inspect proxy health, VM TLS trust and existing
listener ownership manually. The script does not bypass TLS or repair services.
Status prints `HEALTHY`, `UNHEALTHY_OR_DUPLICATE`, or `NOT_RUNNING`; these state
labels (not status command exit zero) are the readiness result. Command failures
exit nonzero. A stop with no exact matches is a no-op.

## Offline contract checks

```powershell
powershell -NoProfile -File scripts/p0/test-tunnels.ps1
```

The test parses and dot-sources definitions without invoking the entrypoint.
Process discovery, start/stop and readiness effects are mocked. It checks exact
ownership, foreign listeners, duplicate prevention, unhealthy existing matches,
PID reuse and early forward-admission failure. It never contacts the VM or starts
or stops a real tunnel. Live detached-process survival, TLS and browser access
remain operator acceptance checks.
