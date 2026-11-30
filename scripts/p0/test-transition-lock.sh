#!/usr/bin/env bash
# Run as root in a disposable Linux test environment; uses only a temp directory.
set -euo pipefail
[[ $EUID == 0 ]] || exit 77
repo=$(cd -- "$(dirname -- "$0")/../.." && pwd)
work=$(mktemp -d /run/nimbusops-test-lock.XXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"

# Extract only the production lock functions, then retarget the machine and
# lock path for the disposable environment. Production constants stay intact.
sed -n -e '/^die()/p' -e '/^absent()/p' -e '/^file_mode()/p' \
    -e '/^lock_exact_machine() {$/,/^}$/p' \
    "$repo/scripts/p0/complete-legacy-and-prepare-durable.sh" \
    | sed -e 's@\$(hostname) == ubuntuserver@$(hostname) == "$(hostname)"@' \
          -e "s@^lock=/run/nimbusops-agent-install-demo.lock@lock=$work/lock@" \
    > functions.sh
printf 'umask 077\nmachine=$(cat /etc/machine-id)\nlock=%q\n' "$work/lock" >> functions.sh
# shellcheck source=/dev/null
source functions.sh

expect() {
    local label=$1 expected=$2
    shift 2
    local out
    out=$("$@" 2>&1) && rc=0 || rc=$?
    if [[ $rc == 0 ]]; then
        printf '%s: unexpected success\n' "$label" >&2
        exit 1
    fi
    if [[ $out != "$expected" ]]; then
        printf '%s: expected [%s], got [%s]\n' "$label" "$expected" "$out" >&2
        exit 1
    fi
    printf 'ok %s\n' "$label"
}

# A missing lock is a normal post-reboot state (/run is tmpfs). It must be
# recreated root:root 0600 with nlink 1, and the exclusive lock acquired.
bash -c 'source "$1"; lock_exact_machine; exec 9<&-' _ "$work/functions.sh"
[[ $(stat -c '%u:%g:%a:%h' "$work/lock") == 0:0:600:1 ]]
printf 'ok missing-lock-recreated\n'

# A symlink is never accepted, and the message names the exact cause.
ln -s "$work/lock-target" "$work/link"
rm -f -- "$work/lock"
ln -s "$work/link" "$work/lock"
expect symlink-rejected "P0_REFUSED lock-file-is-symlink path=$work/lock" \
    bash -c 'source "$1"; lock_exact_machine' _ "$work/functions.sh"

# An unexpected existing mode is reported with observed metadata, not silently
# repaired.
rm -f -- "$work/lock"
install -m 0644 /dev/null "$work/lock"
expect mode-rejected "P0_REFUSED lock-file-metadata expected=0:0:600:1 actual=0:0:644:1 path=$work/lock" \
    bash -c 'source "$1"; lock_exact_machine' _ "$work/functions.sh"

# A held lock is distinct from a missing or malformed lock file.
install -m 0600 /dev/null "$work/lock"
expect active-lock "P0_REFUSED installer-active path=$work/lock" \
    bash -c 'source "$1"; exec 8<"$lock"; flock -n 8; lock_exact_machine' _ "$work/functions.sh"
