#!/usr/bin/env bash
# Transfer this entire reviewed file, verify its SHA-256, then sudo bash FILE.
# Independent operations: sudo bash FILE revoke
#   sudo bash FILE teardown EXACT_DEMO_DEPLOYMENT_UUID
# Teardown needs the demo identity and exact generated unit; partial installs
# that lack these proofs deliberately require manual review instead.
set -euo pipefail
set +x
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset BASH_ENV ENV CDPATH
umask 077
die() { echo "P0_REFUSED $*" >&2; exit 1; }
[[ $EUID == 0 ]] || die 'run sudo bash FILE'
mode=${1:-prepare}
case "$mode:$#" in prepare:0|prepare:1|revoke:1|teardown:2) ;; *) die 'usage: FILE [prepare|revoke|teardown DEPLOYMENT_UUID]' ;; esac
[[ $(cat /etc/machine-id) == aad2ec2ba41a4093ba48bf984d1d9f2d ]] || die machine-id
[[ $(hostname) == ubuntuserver ]] || die hostname
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 && $(uname -m) == x86_64 ]] || die platform
CA=/usr/local/share/ca-certificates/nimbusops-p0.crt
CA_SHA=76a6b5ca323495e6877067f0dbf9912aa1cc3aab99543e7b4058eae0ffc5224c
OLD_CA=/etc/nimbusops-agent/ca-bundle.pem
OLD_SHA=5b8c2e8deaf6657f75dd57cee3007e8a5b43473b5f000a378c78e4a345fd3b7e
HELPER=/usr/local/sbin/nimbusops-p0
RULE=/etc/sudoers.d/99-nimbusops-p0-rehearsal
LEGACY=/usr/local/sbin/nimbusops-fullmvp-20261123-install
STATE=/var/lib/nimbusops-agent-demo
TARGET=/opt/nimbusops-agent-demo
UNIT=/etc/systemd/system/nimbusops-agent-demo.service
sha() { sha256sum -- "$1" | cut -d' ' -f1; }
# Every ancestor must be a real directory; system-owned destination ancestors
# must not be writable by the rehearsal account (or any other non-root user).
safe_path() {
    local p=$1 parent
    [[ ! -L $p ]] || die "symlink $p"
    parent=$(dirname -- "$p")
    while [[ $parent != / ]]; do
        [[ -d $parent && ! -L $parent ]] || die "unsafe ancestor $parent"
        [[ $(stat -c %u "$parent") == 0 ]] || die "ancestor owner $parent"
        (( (8#$(stat -c %a "$parent") & 0022) == 0 )) || die "ancestor writable $parent"
        parent=$(dirname -- "$parent")
    done
}
known_file() {
    safe_path "$1"
    [[ -f $1 && $(stat -c '%u:%g:%a:%h' "$1") == "0:0:$2:1" && $(sha "$1") == "$3" ]] || die "unknown file $1"
}
safe_path "$LEGACY"
[[ -f $LEGACY && $(stat -c '%u:%g:%a:%h' "$LEGACY") == 0:0:700:1 ]] || die historical-helper
safe_path "$OLD_CA"
[[ -f $OLD_CA && $(sha "$OLD_CA") == "$OLD_SHA" ]] || die historical-CA
legacy_before=$(sha "$LEGACY")
historical_status=$(systemctl is-active nimbusops-agent.service || true)
historical_install=$(stat -c '%d:%i:%u:%g:%a' /opt/nimbusops-agent)
preserved() {
    [[ $(sha "$LEGACY") == "$legacy_before" && $(stat -c '%u:%g:%a' "$LEGACY") == 0:0:700 ]] || die historical-helper-changed
    [[ $(sha "$OLD_CA") == "$OLD_SHA" ]] || die historical-CA-changed
    [[ $(systemctl is-active nimbusops-agent.service || true) == "$historical_status" ]] || die historical-service-changed
    [[ $(stat -c '%d:%i:%u:%g:%a' /opt/nimbusops-agent) == "$historical_install" ]] || die historical-install-changed
}
for p in "$HELPER" "$RULE" "$CA" /etc/sudoers.d/98-nimbusops-global-timestamp; do safe_path "$p"; done
[[ ! -e /etc/sudoers.d/98-nimbusops-global-timestamp ]] || die legacy-global-timestamp
if [[ $mode == prepare ]]; then
    # These earlier companions are not installed by this self-contained file.
    # In particular, an old teardown may enumerate unrelated managed containers.
    for p in /usr/local/sbin/nimbusops-p0-cleanup /usr/local/sbin/nimbusops-p0-teardown; do
        safe_path "$p"
        [[ ! -e $p ]] || die "legacy-companion-review-required $p"
    done
fi
work=$(mktemp -d /run/nimbusops-p0-admin.XXXXXX)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/helper" <<'HELPER_BODY'
#!/usr/bin/env bash
set -euo pipefail
set +x
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset BASH_ENV ENV CDPATH
umask 077
PIN=a013624bf480d1a8193865a24923bd8b80386b5cf700982293317eb965f01a26
STATE=/var/lib/nimbusops-agent-demo/agent.json
UNIT=/etc/systemd/system/nimbusops-agent-demo.service
deny() { printf 'NIMBUSOPS_P0_DENIED %s\n' "$1" >&2; exit 2; }
[[ $EUID == 0 ]] || deny root-required
case "${1-}" in
  status)
    [[ $# == 1 ]] || deny status-arguments
    printf 'NIMBUSOPS_P0 status=ACTIVE script_sha256=%s state=%s unit=%s\n' "$PIN" "$STATE" "$UNIT"
    ;;
  test)
    if [[ $# == 3 ]]; then op=$2; path=$3
    elif [[ $# == 4 && $2 == '!' ]]; then op="!$3"; path=$4
    else deny test-arguments; fi
    case "$path" in "$STATE"|"$UNIT") ;; *) deny test-path ;; esac
    case "$op" in -e) /usr/bin/test -e "$path" ;; '!-e') /usr/bin/test ! -e "$path" ;; *) deny test-operator ;; esac
    ;;
  bash)
    [[ $# == 3 && $2 == -c ]] || deny bash-arguments
    got=$(printf '%s' "$3" | /usr/bin/sha256sum | /usr/bin/cut -d' ' -f1)
    [[ $got == "$PIN" ]] || deny script-hash-mismatch
    exec /usr/bin/bash -c "$3"
    ;;
  revoke)
    [[ $# == 1 ]] || deny revoke-arguments
    rule=/etc/sudoers.d/99-nimbusops-p0-rehearsal
    [[ ! -L $rule && -f $rule && $(stat -c '%u:%g:%a:%h' "$rule") == 0:0:440:1 ]] || deny sudoers-collision
    printf '%s\n' '# P0 rehearsal only; revoke independently of teardown.' 'ubuntuserver ALL=(root) NOPASSWD: /usr/local/sbin/nimbusops-p0' | cmp -s - "$rule" || deny sudoers-content
    [[ ! -L /usr/local/sbin/nimbusops-p0 && $(stat -c '%u:%g:%a:%h' /usr/local/sbin/nimbusops-p0) == 0:0:755:1 ]] || deny helper-collision
    /bin/rm -- "$rule" /usr/local/sbin/nimbusops-p0
    printf 'NIMBUSOPS_P0 revoked\n'
    ;;
  *) deny unknown-action ;;
esac
HELPER_BODY
printf '%s\n' '# P0 rehearsal only; revoke independently of teardown.' 'ubuntuserver ALL=(root) NOPASSWD: /usr/local/sbin/nimbusops-p0' > "$work/rule"
for spec in "$HELPER:755:helper" "$RULE:440:rule"; do
    IFS=: read -r path perms candidate <<< "$spec"
    if [[ -e $path ]]; then known_file "$path" "$perms" "$(sha "$work/$candidate")"; fi
done
if [[ $mode == revoke ]]; then
    # Root can also finish revocation after an interrupted partial preparation.
    rm -f -- "$RULE" "$HELPER"
    visudo -c
    preserved
    echo REVOCATION_CONFIRMED
    exit 0
fi
if [[ $mode == teardown ]]; then
    deployment=$2
    [[ $deployment =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] || die deployment-id
    safe_path "$STATE"; safe_path "$TARGET"; safe_path "$UNIT"
    [[ -d $STATE && -d $TARGET && -f $UNIT ]] || die incomplete-demo-review-required
    [[ ! -e $UNIT.d && ! -L $UNIT.d && ! -e /run/systemd/system/nimbusops-agent-demo.service && ! -L /run/systemd/system/nimbusops-agent-demo.service ]] || die unit-override
    lock=/run/nimbusops-agent-install-demo.lock
    safe_path "$lock"
    if [[ -e $lock ]]; then
        [[ -f $lock && $(stat -c '%u:%g:%a:%h' "$lock") == 0:0:600:1 ]] || die install-lock-collision
    fi
    exec 9>"$lock"
    flock -n 9 || die installer-running
    [[ ! -L $STATE/agent.json && -f $STATE/agent.json ]] || die demo-identity
    [[ $(stat -c %U "$STATE") == nimbusops-agent-demo && $(stat -c %u "$TARGET") == 0 ]] || die demo-owner
    [[ $(getent passwd nimbusops-agent-demo | cut -d: -f6-7) == /var/lib/nimbusops-agent-demo:/usr/sbin/nologin ]] || die demo-account
    # Exact installer output, not a substring match that could accept another unit.
    cat > "$work/unit" <<'UNIT_BODY'
[Unit]
Description=NimbusOps telemetry agent
After=network-online.target
Wants=network-online.target
[Service]
User=nimbusops-agent-demo
Group=nimbusops-agent-demo
ExecStart=/opt/nimbusops-agent-demo/venv/bin/python -m nimbusops_agent  --server-url https://127.0.0.1:28443 --hostname ubuntuserver --state-file /var/lib/nimbusops-agent-demo/agent.json
Restart=on-failure
RestartSec=10
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/var/lib/nimbusops-agent-demo /run/docker.sock
[Install]
WantedBy=multi-user.target
UNIT_BODY
    known_file "$UNIT" 600 "$(sha "$work/unit")"
    [[ $(systemctl show nimbusops-agent-demo.service -p FragmentPath --value) == "$UNIT" ]] || die effective-unit-path
    [[ -z $(systemctl show nimbusops-agent-demo.service -p DropInPaths --value) ]] || die effective-unit-dropins
    known_file "$CA" 644 "$CA_SHA"
    host=$(python3 - "$STATE/agent.json" /var/lib/nimbusops-agent/agent.json <<'HOST_PY'
import json, os, sys, uuid
host = json.load(open(sys.argv[1]))['host_id']
assert str(uuid.UUID(host)) == host
# A mistakenly reused historical identity must never authorize its container.
# Historical installations need not use this identity file. If it does exist,
# reject symlinks/unreadable or malformed content rather than ignoring it.
if os.path.lexists(sys.argv[2]):
    assert not os.path.islink(sys.argv[2]), 'historical identity symlink'
    historical = json.load(open(sys.argv[2]))['host_id']
    assert str(uuid.UUID(historical)) == historical
    assert host[:8] != historical[:8], 'demo/historical identity collision'
print(host)
HOST_PY
)
    name=nimbusops-nginx-demo-${host:0:8}
    # Daemon failure must not masquerade as container absence.
    docker ps -a --no-trunc --format '{{.Names}}' > "$work/names"
    container=''
    if grep -Fxq "$name" "$work/names"; then
        docker inspect --type container "$name" > "$work/container.json"
        container=$(python3 - "$work/container.json" "$name" "$deployment" <<'OWNER_PY'
import json, re, sys
c, = json.load(open(sys.argv[1]))
assert c['Name'] == '/' + sys.argv[2]
assert c['Config']['Labels']['nimbusops.managed'] == 'true'
assert c['Config']['Labels']['nimbusops.deployment'] == sys.argv[3]
assert re.fullmatch('[0-9a-f]{64}', c['Id'])
print(c['Id'])
OWNER_PY
)
    fi
    # Keep evidence root-only: identity tokens are never copied or printed.
    evidence=$(mktemp -d /var/log/nimbusops-p0-teardown.XXXXXX)
    cp "$work/names" "$evidence/container-names.txt"
    [[ ! -f $work/container.json ]] || cp "$work/container.json" "$evidence/owned-container.json"
    journalctl -u nimbusops-agent-demo.service -n 200 --no-pager > "$evidence/journal.txt"
    # Quiesce the executor before removing its exact immutable container ID.
    systemctl disable --now nimbusops-agent-demo.service
    if [[ -n $container ]]; then docker stop "$container"; docker rm "$container"; fi
    rm -- "$UNIT"
    systemctl daemon-reload
    userdel nimbusops-agent-demo
    if getent group nimbusops-agent-demo >/dev/null; then groupdel nimbusops-agent-demo; fi
    # No image/volume/network operations and no traversal of other instances.
    rm -rf --one-file-system -- "$STATE" "$TARGET"
    rm -- "$CA"
    update-ca-certificates
    preserved
    echo "TEARDOWN_COMPLETE evidence=$evidence (authorization revocation is separate)"
    exit 0
fi
# Complete all collision checks before changing trust or granting authorization.
if [[ -e $CA ]]; then
    known_file "$CA" 644 "$CA_SHA"
    cp -- "$CA" "$work/ca.crt"
else
    source_ca=/home/ubuntuserver/nimbusops-p0-ca.pem
    [[ -f $source_ca && ! -L $source_ca ]] || die source-CA
    # Copy first, then hash the root-private snapshot: no hash/copy race.
    cp -- "$source_ca" "$work/ca.crt"
    [[ $(sha "$work/ca.crt") == "$CA_SHA" ]] || die source-CA-hash
fi
# Bounded, verified TLS probe BEFORE persistent changes; never -k.
curl --fail --silent --show-error --proto '=https' --tlsv1.2 --connect-timeout 5 --max-time 15 --cacert "$work/ca.crt" https://127.0.0.1:28443/api/v1/health
visudo -cf "$work/rule"
visudo -c
if [[ ! -e $CA ]]; then install -o root -g root -m 0644 "$work/ca.crt" "$CA"; fi
update-ca-certificates
curl --fail --silent --show-error --proto '=https' --tlsv1.2 --connect-timeout 5 --max-time 15 https://127.0.0.1:28443/api/v1/health
if [[ ! -e $HELPER ]]; then install -o root -g root -m 0755 "$work/helper" "$HELPER"; fi
if [[ ! -e $RULE ]]; then install -o root -g root -m 0440 "$work/rule" "$RULE"; fi
visudo -c
runuser -u ubuntuserver -- sudo -n "$HELPER" status
preserved
echo READY_FOR_P0_REHEARSAL
