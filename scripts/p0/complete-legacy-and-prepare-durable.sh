#!/usr/bin/env bash
# Exact rehearsal only. Run as root only after the product records ADMIN approval.
set +x
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset BASH_ENV ENV CDPATH PYTHONPATH PYTHONHOME
umask 077
die() { { printf 'P0_REFUSED'; printf ' %s' "$@"; printf '\n'; } >&2; exit 1; }
sha() { sha256sum -- "$1" | cut -d' ' -f1; }
machine=aad2ec2ba41a4093ba48bf984d1d9f2d
job=fe7aaf42-5140-4cc0-9a26-39ca6c7d23c5
target=c48c65d1-7420-46f5-9c35-8a0e8d2d7d0f
helper=/usr/local/sbin/nimbusops-p0
verifier=/usr/local/sbin/nimbusops-p0-legacy-verify
old_helper=cb10a722734c4b400d25816fd206c1d31fe8087a23379ba705d746605440b499
new_helper=96d04b4c83785439b1875071c1c7cff5925981ab2eb84692ca0e2e7941cc65f7
launch_pin=c4c79e58a081f701733804e6988e3b34383c48ccf389183e1dffb99f63852876
reader_pin=fa8771176891999804c4da57c899bdc4ed7e54d76f2f3595052fb98cf789788c
ca_sha=ebbb4bb6929e7cf1e1342fd7fba24544165a36567b0f5ebeb06af6c740088e22
legacy_ca_sha=5b8c2e8deaf6657f75dd57cee3007e8a5b43473b5f000a378c78e4a345fd3b7e
source_ca=/etc/nimbusops-p0-demo-ca.pem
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
prepare_ca() {
    local candidate=$1 action=--persist
    if ! absent "$ca_dir"; then
        dir_mode "$ca_dir" 0:0:755 || die unexpected-demo-CA-directory
        if ! absent "$ca_dir/ca-bundle.pem"; then
            file_mode "$ca_dir/ca-bundle.pem" 0:0:644:1 &&
                [[ $(sha "$ca_dir/ca-bundle.pem") == "$ca_sha" ]] || die unexpected-demo-CA-bundle
            action=--check
        fi
        [[ -z $(find "$ca_dir" -mindepth 1 -maxdepth 1 ! -name ca-bundle.pem -printf x -quit) ]] || die unexpected-demo-CA-contents
    fi
    # Keep the pinned release's checks. Report only known diagnostic strings,
    # never exception arguments from PEM decoding, unexpected paths, or env.
    python3 - "$candidate" "$action" <<'PY'
import runpy, ssl, sys

try:
    helper = runpy.run_path("demo-ca.py")
    bundle = helper["checked_bundle"](sys.argv[1])
    if sys.argv[2] == "--persist":
        helper["persist_bundle"](bundle)
except (OSError, ValueError) as exc:
    reasons = {
        "invalid absolute CA bundle path",
        "CA bundle path must be root-controlled",
        "CA bundle must be a regular file",
        "CA bundle must not contain private keys",
        "CA bundle has no CA certificates",
        "unsafe CA configuration directory",
        "CA configuration directory must have mode 0755",
    }
    if isinstance(exc, (ssl.SSLError, UnicodeError)):
        reason = "invalid ASCII PEM certificate data"
    elif isinstance(exc, FileNotFoundError):
        reason = "CA path missing"
    elif isinstance(exc, PermissionError):
        reason = "CA path access denied"
    elif isinstance(exc, OSError):
        reason = f"CA file operation failed (errno {exc.errno})"
    else:
        reason = str(exc) if str(exc) in reasons else "CA validation failed"
    raise SystemExit(f"P0_CA_REFUSED {reason}") from None
PY
}

write_public_ca() {
    cat <<'PEM'
-----BEGIN CERTIFICATE-----
MIIDFzCCAf+gAwIBAgIUKJ/UjzhU4I4Nf4Dywx0cEO5Bsc8wDQYJKoZIhvcNAQEL
BQAwIjEgMB4GA1UEAwwXTmltYnVzT3BzIFAwIGRlbW8gQ0EgdjIwHhcNMjYxMTI1
MTYzNTA1WhcNMjYxMTI3MTY0MDA1WjAiMSAwHgYDVQQDDBdOaW1idXNPcHMgUDAg
ZGVtbyBDQSB2MjCCASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoCggEBAKzZVxkD
aIOqc/i30pu1SFxt/ZUpQ7hWZO1WEXTTyxnYAW2LECdBpxPokh/3/6IseTE3TWU+
HW3/JQf4LGhuojKrb3/74yztLlxoMm3QBcvbmnKvy0pG6GWBfSSp2FuA7Wj7EIn3
lPMjqQYhC4G+wIvuh1/XJ4NW9Bb4Kn2wvtLOYtWfxgHFnOLfbJ9oq8xrmmZZ2CxN
BmofA2J3ekv7caSWXKSjNY9jJ1rnsMy3YumB6aLnS51N9EuzB4b1Qo1B1ft1gnKP
gNVxIazlGVKWRJaS56EaDNW9edjNNtQ1IwdGeXPB3Y6updkM8YxRlR+be5YlfDeZ
xVDr7PLhJqlhzh0CAwEAAaNFMEMwEgYDVR0TAQH/BAgwBgEB/wIBADAOBgNVHQ8B
Af8EBAMCAQYwHQYDVR0OBBYEFIw2vDfzTnJr1I2cO108PyXeSPVjMA0GCSqGSIb3
DQEBCwUAA4IBAQAiTOJr2NnLUR2lCN6y+qN4bMGgpweKRxyBe5+NYA3sSwERaC+M
a6a4kMFQTyCneutwylU9oVABwV5mxxSr5jGa2joiULl6U/SQQU5op79RGTjF498K
fygDcfSuNdrIuJSg0T7vSuO5bGed6y5d/UPJPQF1UGSQIu3XA0LiOQVKXEEnYbGs
4T7w4yxpYDblOYbfmgrCK+U8d+LIsVjOLiPsUukcf/Y2IihDpJJ7npZFeXiW9A8R
vRaJ4SqTsNAP2Htbn6DIucKyXG0US/gjHwyppA5gc8icHC870qY8XiKlXFPUFXSl
CC39HDMBQA1mpd+a728SYZC49r5fCCoHRAl/
-----END CERTIFICATE-----
PEM
}
lock_exact_machine() {
    [[ $EUID == 0 && $(cat /etc/machine-id) == "$machine" && $(hostname) == ubuntuserver ]] || die machine
    [[ ! -L $lock ]] || die lock-file-is-symlink path="$lock"
    if absent "$lock"; then
        # /run is tmpfs: a guest reboot clears the installer lock. Recreate it
        # only with the pinned root-owned 0600 metadata, with noclobber so a
        # racing creator cannot be truncated, then acquire it before mutation.
        set -o noclobber
        exec 9>"$lock" || die lock-file-create-failed path="$lock"
        set +o noclobber
    else
        [[ -f $lock ]] || die lock-file-not-regular path="$lock"
        local meta
        meta=$(stat -c '%u:%g:%a:%h' -- "$lock" 2>/dev/null) || die lock-file-stat-failed path="$lock"
        [[ $meta == 0:0:600:1 ]] || die lock-file-metadata expected=0:0:600:1 actual="$meta" path="$lock"
        exec 9<"$lock" || die lock-file-open-failed path="$lock"
    fi
    flock -n 9 || die installer-active path="$lock"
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
file_mode "$helper" 0:0:755:1 || die current-helper
helper_sha=$(sha "$helper")
[[ $helper_sha == "$old_helper" || $helper_sha == "$new_helper" ]] || die current-helper
absent "$receipt" || die receipt-already-exists
[[ $(sha /etc/nimbusops-agent/ca-bundle.pem) == "$legacy_ca_sha" ]] || die historical-CA
systemctl is-active --quiet nimbusops-agent.service || die historical-service
dir_mode /opt/nimbusops-agent-demo 0:0:755 && dir_mode "$venv" 0:0:755 || die venv-owner
membership=$(id -G "$account")
[[ ( $membership == '985 110' || $membership == 985 ) && $(getent group docker | cut -d: -f3) == 110 ]] || die unexpected-demo-membership
if ! absent "$helper.new"; then
    [[ $helper_sha == "$old_helper" ]] && file_mode "$helper.new" 0:0:755:1 &&
        [[ $(sha "$helper.new") == "$new_helper" ]] || die helper-staging-collision
fi

work=$(mktemp -d /run/nimbusops-p0-transition.XXXXXX)
trap 'rm -rf -- "$work"' EXIT
write_public_ca > "$work/ca.pem"
[[ $(sha "$work/ca.pem") == "$ca_sha" ]] || die embedded-CA-hash
curl --fail --silent --show-error --max-time 15 --proto '=https' --cacert "$work/ca.pem" \
    https://127.0.0.1:28443/releases/nimbusops-agent-1.0.0rc2-p0-selfservice2-ubuntu24.04-amd64.tar.gz -o "$work/agent.tar.gz"
[[ $(sha "$work/agent.tar.gz") == 0598a5472e8fcf33ab05805921a3eb18cc57294d51ef63ca1664d401021744a0 ]] || die archive-pin
tar -xzf "$work/agent.tar.gz" -C "$work" prepare-ca.py nimbusops_agent
sed 's@CONFIG_DIR = Path("/etc/nimbusops-agent")@CONFIG_DIR = Path("/etc/nimbusops-agent-demo")@' "$work/prepare-ca.py" > "$work/demo-ca.py"
site="$venv/lib/python3.12/site-packages"
diff -qr -x __pycache__ -- "$work/nimbusops_agent" "$site/nimbusops_agent" || die agent-package-drift
[[ -z $(find /opt/nimbusops-agent-demo -xdev ! -type l \( ! -uid 0 -o -perm /022 \) -printf x -quit) ]] || die writable-venv
if absent "$source_ca"; then
    install -m 0644 -- "$work/ca.pem" "$source_ca"
fi
file_mode "$source_ca" 0:0:644:1 && [[ $(sha "$source_ca") == "$ca_sha" ]] || die unexpected-demo-CA-source
(cd "$work"; prepare_ca "$source_ca")
namei -l "$source_ca" "$ca_dir/ca-bundle.pem"
env -i PATH="$PATH" HOME="$state" USER="$account" LOGNAME="$account" \
    runuser -u "$account" -- "$venv/bin/python" -IB - "$source_ca" "$ca_dir/ca-bundle.pem" <<'PY'
import os
import sys
from pathlib import Path
import httpx
from nimbusops_agent.tls import custom_ca_context

if os.geteuid() != 993 or os.getegid() != 985:
    raise SystemExit("P0_AGENT_CA_REFUSED unexpected account")
for label, path in zip(("source", "persisted"), sys.argv[1:]):
    try:
        Path(path).read_bytes()
    except OSError as exc:
        raise SystemExit(f"P0_AGENT_CA_REFUSED {label} unreadable (errno {exc.errno})") from None
try:
    verify = custom_ca_context(sys.argv[2])
except ValueError:
    raise SystemExit("P0_AGENT_CA_REFUSED persisted PEM is invalid for agent TLS") from None
try:
    with httpx.Client(verify=verify, timeout=5) as client:
        result = client.get("https://127.0.0.1:28443/api/v1/health")
except httpx.RequestError as exc:
    from ssl import SSLCertVerificationError
    cause = exc.__cause__
    while cause is not None and not isinstance(cause, SSLCertVerificationError):
        cause = cause.__cause__
    if cause is not None:
        raise SystemExit(f"P0_AGENT_HTTPS_FAILED certificate verification code {cause.verify_code}") from None
    raise SystemExit(f"P0_AGENT_HTTPS_FAILED {type(exc).__name__}") from None
if result.status_code != 200:
    raise SystemExit(f"P0_AGENT_HTTPS_FAILED HTTP {result.status_code}")
print("P0_AGENT_HTTPS_200 uid=993 source_and_bundle_readable")
PY

# Keep the root-owned package, empty namespaced state and dedicated account
# for the next approved install. Revoke the partial install's Docker group grant.
if [[ $membership == '985 110' ]]; then
    gpasswd -d "$account" docker
fi
quiescent
[[ $(id -G "$account") == 985 ]] || die unexpected-demo-membership
{
    printf '%s\n' '#!/usr/bin/env bash' 'set +x' 'set -euo pipefail' 'export PATH=/usr/sbin:/usr/bin:/sbin:/bin' 'umask 077'
    declare -p machine lock unit state account receipt proof
    declare -f die absent file_mode dir_mode lock_exact_machine quiescent verify_receipt
    printf '%s\n' 'verify_receipt "$@"'
} > "$work/verifier"
bash -n "$work/verifier"
if ! absent "$verifier" || [[ $helper_sha == "$new_helper" ]]; then
    file_mode "$verifier" 0:0:700:1 && cmp -s "$work/verifier" "$verifier" || die unexpected-verifier
fi
if [[ $helper_sha == "$old_helper" ]]; then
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
    [[ $(sha "$work/helper") == "$new_helper" ]] || die generated-helper-hash
fi
visudo -c
if absent "$verifier"; then
    install -m 0700 -- "$work/verifier" "$verifier"
fi
if [[ $helper_sha == "$old_helper" ]]; then
    if absent "$helper.new"; then
        install -m 0755 -- "$work/helper" "$helper.new"
    fi
    mv -T -- "$helper.new" "$helper"
fi
file_mode "$helper" 0:0:755:1 && [[ $(sha "$helper") == "$new_helper" ]] || die installed-helper-hash
[[ $(sha /etc/nimbusops-agent/ca-bundle.pem) == "$legacy_ca_sha" ]] || die historical-CA
systemctl is-active --quiet nimbusops-agent.service || die historical-service
printf '%s\n' "$proof" > "$receipt"
printf 'P0_TRANSITION_PREPARED helper_sha256=%s receipt_sha256=%s\n' "$(sha "$helper")" "$(sha "$receipt")"
