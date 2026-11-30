#!/usr/bin/env bash
# Run as root in a disposable Linux test environment; uses only a temp directory.
set -euo pipefail
[[ $EUID == 0 ]] || exit 77
repo=$(cd -- "$(dirname -- "$0")/../.." && pwd)
work=$(mktemp -d /run/nimbusops-test-ca.XXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
sed -n -e '/^die()/p' -e '/^sha()/p' -e '/^absent()/p' -e '/^file_mode()/p' -e '/^dir_mode()/p' -e '/^prepare_ca() {$/,/^}$/p' "$repo/scripts/p0/complete-legacy-and-prepare-durable.sh" > functions.sh
# shellcheck source=/dev/null
source functions.sh
cp "$repo/deploy/prepare-ca.py" demo-ca.py
sed -i "s@/etc/nimbusops-agent@$work/demo@" demo-ca.py
ca_dir=$work/demo
source_ca=$work/source.pem
openssl req -new -x509 -newkey rsa:2048 -nodes -subj /CN=leaf -days 1 \
    -addext basicConstraints=critical,CA:FALSE -keyout leaf.key -out leaf.pem 2>/dev/null
openssl req -new -x509 -newkey rsa:2048 -nodes -subj /CN=demo-ca -days 1 \
    -addext basicConstraints=critical,CA:TRUE -keyout ca.key -out ca.pem 2>/dev/null

if (prepare_ca "$work/leaf.pem") > failure 2>&1; then
    echo 'leaf-only PEM was accepted' >&2; exit 1
fi
grep -F 'CA bundle has no CA certificates' failure || { cat failure >&2; exit 1; }
[[ ! -e $ca_dir ]]

ca_sha=$(sha ca.pem)
install -m 0644 ca.pem "$source_ca"
prepare_ca "$source_ca"
[[ $(sha "$ca_dir/ca-bundle.pem") == "$ca_sha" ]]
inode=$(stat -c %i "$ca_dir/ca-bundle.pem")
prepare_ca "$source_ca"
[[ $(stat -c %i "$ca_dir/ca-bundle.pem") == "$inode" ]]

install -m 0644 leaf.pem "$ca_dir/ca-bundle.pem"
if (prepare_ca "$source_ca") > failure 2>&1; then
    echo 'unexpected partial bundle was overwritten' >&2; exit 1
fi
grep -F 'unexpected-demo-CA-bundle' failure
cmp leaf.pem "$ca_dir/ca-bundle.pem"
