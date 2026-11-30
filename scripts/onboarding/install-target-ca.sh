#!/usr/bin/env bash
# Install a public CA PEM on a target at an explicit path, without changing
# system trust or sudo policy. Run once with sudo by the target operator:
#   sudo bash install-target-ca.sh /path/to/ca.pem /etc/nimbusops-az01-ca.pem
set -euo pipefail

usage() {
  echo "usage: sudo bash $0 <source-ca.pem> <absolute-destination-path>" >&2
  exit 2
}

[ "$#" -eq 2 ] || usage
src=$1
dst=$2
[ "$(id -u)" -eq 0 ] || { echo "must run as root" >&2; exit 2; }
[[ "$src" == /* ]] || { echo "source must be an absolute path" >&2; exit 2; }
[[ "$dst" =~ ^/[A-Za-z0-9_./-]+$ ]] || { echo "destination must be a simple absolute path" >&2; exit 2; }
case "$dst/" in *"/../"*|*"//"*) echo "destination rejects traversal" >&2; exit 2;; esac
[ -f "$src" ] && [ ! -L "$src" ] || { echo "source must be a regular file, not a symlink" >&2; exit 2; }

# Reject a leaf-only PEM: the installer contract needs at least one CA certificate.
openssl crl2pkcs7 -nocrl -certfile "$src" 2>/dev/null \
  | openssl pkcs7 -print_certs -noout 2>/dev/null | grep -q '^subject=' \
  || { echo "source contains no parseable certificate" >&2; exit 2; }
openssl x509 -in "$src" -noout -ext basicConstraints 2>/dev/null | grep -q 'CA:TRUE' \
  || { echo "source has no CA:TRUE certificate; use a public CA bundle, not a leaf" >&2; exit 2; }

parent=$(dirname "$dst")
[ -d "$parent" ] && [ ! -L "$parent" ] || { echo "parent directory must exist and not be a symlink" >&2; exit 2; }
[ "$(stat -c '%u:%g' "$parent")" = '0:0' ] || { echo "parent directory must be root-owned" >&2; exit 2; }
[ "$(stat -c '%a' "$parent")" = '755' ] || { echo "parent directory must be mode 0755" >&2; exit 2; }

sha=$(sha256sum "$src" | cut -d' ' -f1)
if [ -e "$dst" ] || [ -L "$dst" ]; then
  [ -f "$dst" ] && [ ! -L "$dst" ] || { echo "destination is not a regular file" >&2; exit 2; }
  existing=$(sha256sum "$dst" | cut -d' ' -f1)
  [ "$existing" = "$sha" ] || { echo "destination holds different content; refusing to overwrite" >&2; exit 2; }
  echo "ALREADY_INSTALLED $dst sha256=$sha"
  exit 0
fi

umask 022
install -o root -g root -m 0644 "$src" "$dst"
[ "$(sha256sum "$dst" | cut -d' ' -f1)" = "$sha" ] || { echo "verification failed" >&2; exit 2; }
echo "INSTALLED $dst sha256=$sha"
