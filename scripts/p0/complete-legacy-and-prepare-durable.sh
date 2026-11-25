#!/usr/bin/env bash
# Exact rehearsal only. Run as root only after the product records ADMIN approval.
set +x
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset BASH_ENV ENV CDPATH PYTHONPATH PYTHONHOME
umask 077
die() { printf 'P0_REFUSED %s\n' "$1" >&2; exit 1; }
sha() { sha256sum -- "$1" | cut -d' ' -f1; }
machine=aad2ec2ba41a4093ba48bf984d1d9f2d
job=fe7aaf42-5140-4cc0-9a26-39ca6c7d23c5
target=c48c65d1-7420-46f5-9c35-8a0e8d2d7d0f
helper=/usr/local/sbin/nimbusops-p0
verifier=/usr/local/sbin/nimbusops-p0-legacy-verify
old_helper=cb10a722734c4b400d25816fd206c1d31fe8087a23379ba705d746605440b499
launch_pin=4dc2f658f5f172551475119c2a9d8274545819d1a14c2eb8dd2f5c37bcd34cf8
reader_pin=fa8771176891999804c4da57c899bdc4ed7e54d76f2f3595052fb98cf789788c
ca_sha=76a6b5ca323495e6877067f0dbf9912aa1cc3aab99543e7b4058eae0ffc5224c
legacy_ca_sha=5b8c2e8deaf6657f75dd57cee3007e8a5b43473b5f000a378c78e4a345fd3b7e
source_ca=/usr/local/share/ca-certificates/nimbusops-p0.crt
ca_dir=/etc/nimbusops-agent-demo
venv=/opt/nimbusops-agent-demo/venv
state=/var/lib/nimbusops-agent-demo
unit=/etc/systemd/system/nimbusops-agent-demo.service
receipt=/var/lib/nimbusops-p0-cancel-$job
lock=/run/nimbusops-agent-install-demo.lock
account=nimbusops-agent-demo
proof="NIMBUSOPS/CANCEL/1 $job $target 1 $machine"

absent() { [[ ! -e $1 && ! -L $1 ]]; }
file_mode() { [[ ! -L $1 && -f $1 && $(stat -c '%u:%g:%a:%h' "$1") == "$2" ]]; }
dir_mode() { [[ ! -L $1 && -d $1 && $(stat -c '%u:%g:%a' "$1") == "$2" ]]; }
lock_exact_machine() {
    [[ $EUID == 0 && $(cat /etc/machine-id) == "$machine" && $(hostname) == ubuntuserver ]] || die machine
    file_mode "$lock" 0:0:600:1 || die lock-file
    exec 9<"$lock"
    flock -n 9 || die installer-active
}

quiescent() {
    local p status
    for p in "$unit" "$unit.d" "/run/systemd/system/${unit##*/}" "/run/systemd/system/${unit##*/}.d"; do
        absent "$p" || die unexpected-demo-unit
    done
    [[ $(systemctl show --value -p LoadState "${unit##*/}") == not-found ]] || die demo-unit-loaded
    [[ $(systemctl show --value -p LoadState session-34.scope) == not-found ]] || die old-session-loaded
    if pgrep -u "$account" >/dev/null; then die demo-process-active; else status=$?; fi
    [[ $status == 1 ]] || die process-probe
    dir_mode "$state" 993:985:700 || die state-owner
    p=$(find "$state" -mindepth 1 -maxdepth 1 -printf x -quit) || die state-scan
    [[ -z $p ]] || die unexpected-demo-state
}

verify_receipt() {
    [[ $# == 0 ]] || die verify-arguments
    lock_exact_machine
    quiescent
    [[ $(getent passwd "$account") == "$account:x:993:985::${state}:/usr/sbin/nologin" ]] || die account
    [[ $(id -G "$account") == 985 ]] || die unexpected-demo-membership
    file_mode "$receipt" 0:0:600:1 || die receipt
    printf '%s\n' "$proof" | cmp -s - "$receipt" || die receipt-binding
    cat -- "$receipt"
}

[[ $# == 0 ]] || die arguments
lock_exact_machine
quiescent
[[ $(getent passwd "$account") == "$account:x:993:985::${state}:/usr/sbin/nologin" ]] || die account
file_mode "$helper" 0:0:755:1 && [[ $(sha "$helper") == "$old_helper" ]] || die current-helper
absent "$verifier" && absent "$receipt" && absent "$ca_dir" || die output-collision
[[ $(sha "$source_ca") == "$ca_sha" && $(sha /etc/nimbusops-agent/ca-bundle.pem) == "$legacy_ca_sha" ]] || die CA-hash
systemctl is-active --quiet nimbusops-agent.service || die historical-service
dir_mode /opt/nimbusops-agent-demo 0:0:755 && dir_mode "$venv" 0:0:755 || die venv-owner
[[ $(id -G "$account") == '985 110' && $(getent group docker | cut -d: -f3) == 110 ]] || die unexpected-demo-membership
absent "$helper.new" || die helper-staging-collision

work=$(mktemp -d /run/nimbusops-p0-transition.XXXXXX)
trap 'rm -rf -- "$work"' EXIT
curl --fail --silent --show-error --max-time 15 --proto '=https' --cacert "$source_ca" \
    https://127.0.0.1:28443/releases/nimbusops-agent-1.0.0rc2-p0-selfservice2-ubuntu24.04-amd64.tar.gz -o "$work/agent.tar.gz"
[[ $(sha "$work/agent.tar.gz") == 0598a5472e8fcf33ab05805921a3eb18cc57294d51ef63ca1664d401021744a0 ]] || die archive-pin
tar -xzf "$work/agent.tar.gz" -C "$work" prepare-ca.py nimbusops_agent
sed 's@CONFIG_DIR = Path("/etc/nimbusops-agent")@CONFIG_DIR = Path("/etc/nimbusops-agent-demo")@' "$work/prepare-ca.py" > "$work/demo-ca.py"
site="$venv/lib/python3.12/site-packages"
diff -qr -x __pycache__ -- "$work/nimbusops_agent" "$site/nimbusops_agent" || die agent-package-drift
[[ -z $(find /opt/nimbusops-agent-demo -xdev ! -type l \( ! -uid 0 -o -perm /022 \) -printf x -quit) ]] || die writable-venv
python3 "$work/demo-ca.py" "$source_ca" --persist
runuser -u "$account" -- "$venv/bin/python" -IB - "$ca_dir/ca-bundle.pem" <<'PY'
import sys
import httpx
from nimbusops_agent.tls import custom_ca_context

with httpx.Client(verify=custom_ca_context(sys.argv[1]), timeout=5) as client:
    result = client.get("https://127.0.0.1:28443/api/v1/health")
    if result.status_code != 200:
        raise SystemExit("P0_AGENT_HTTPS_FAILED")
    print("P0_AGENT_HTTPS_200")
PY

# Keep the root-owned package, empty namespaced state and dedicated account
# for the next approved install. Revoke the partial install's Docker group grant.
gpasswd -d "$account" docker
quiescent
[[ $(id -G "$account") == 985 ]] || die unexpected-demo-membership
{
    printf '%s\n' '#!/usr/bin/env bash' 'set +x' 'set -euo pipefail' 'export PATH=/usr/sbin:/usr/bin:/sbin:/bin'
    declare -p machine lock unit state account receipt proof
    declare -f die absent file_mode dir_mode lock_exact_machine quiescent verify_receipt
    printf '%s\n' 'verify_receipt "$@"'
} > "$work/verifier"
bash -n "$work/verifier"
python3 - "$helper" "$work/helper" "$launch_pin" "$reader_pin" "$verifier" <<'PY'
import pathlib, sys

old, new, launch, reader, verifier = sys.argv[1:]
text = pathlib.Path(old).read_text()
old_pin = "a013624bf480d1a8193865a24923bd8b80386b5cf700982293317eb965f01a26"
check = '[[ $got == "$PIN" ]] || deny script-hash-mismatch'
if text.count(old_pin) != 1 or text.count(check) != 1 or text.count("  revoke)") != 1:
    raise SystemExit("P0_HELPER_CONTRACT_CHANGED")
text = text.replace(old_pin, launch).replace(check, f'[[ $got == "$PIN" || $got == {reader} ]] || deny script-hash-mismatch')
text = text.replace("  revoke)", f"  legacy-cleanup-status)\n    [[ $# == 1 ]] || deny cleanup-status-arguments\n    exec /usr/bin/bash {verifier}\n    ;;\n  revoke)")
pathlib.Path(new).write_text(text)
PY
bash -n "$work/helper"
visudo -c
install -m 0700 -- "$work/verifier" "$verifier"
install -m 0755 -- "$work/helper" "$helper.new"
mv -T -- "$helper.new" "$helper"
[[ $(sha /etc/nimbusops-agent/ca-bundle.pem) == "$legacy_ca_sha" ]] || die historical-CA
systemctl is-active --quiet nimbusops-agent.service || die historical-service
printf '%s\n' "$proof" > "$receipt"
printf 'P0_TRANSITION_PREPARED helper_sha256=%s receipt_sha256=%s\n' "$(sha "$helper")" "$(sha "$receipt")"
