#!/usr/bin/env bash
# Read-only evidence collection for the 2026-11-25 P0 attempt; not a release proof.
set +x
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 && $# == 0 ]]
[[ $(cat /etc/machine-id) == aad2ec2ba41a4093ba48bf984d1d9f2d ]]
lock=/run/nimbusops-agent-install-demo.lock
[[ ! -L $lock && -f $lock && $(stat -c '%u:%a:%h' "$lock") == 0:600:1 ]]
exec 9<"$lock"
flock -n 9 || { printf '%s\n' 'live_lock=busy'; exit 3; }
printf '%s\n' 'live_lock=acquired_for_inspection'
for path in /var/lib/nimbusops-agent-demo/agent.json /etc/systemd/system/nimbusops-agent-demo.service; do
  if [[ -e $path || -L $path ]]; then printf 'present=%s\n' "$path"; else printf 'absent=%s\n' "$path"; fi
done
systemctl show nimbusops-agent-demo.service -p LoadState -p ActiveState -p MainPID
journalctl -q --no-pager -o json _SYSTEMD_UNIT=session-34.scope \
  --since '2026-11-25 14:54:40 UTC' --until '2026-11-25 14:58:00 UTC' |
  python3 -c '
import datetime, json, sys
for line in sys.stdin:
    entry = json.loads(line)
    ident = entry.get("SYSLOG_IDENTIFIER")
    message = entry.get("MESSAGE", "")
    if not isinstance(message, str) or ident not in {"sudo", "sshd", "useradd", "usermod", "runuser"}:
        continue
    at = datetime.datetime.fromtimestamp(int(entry["__REALTIME_TIMESTAMP"]) / 1e6, datetime.timezone.utc)
    category = next((value for value in ("session opened", "session closed", "Received disconnect") if value in message), "other")
    print(at.isoformat(), ident, category)
'
printf '%s\n' 'legacy_installer_exit=not_proven_by_this_inspection'
