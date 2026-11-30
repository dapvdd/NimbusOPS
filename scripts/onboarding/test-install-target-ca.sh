#!/usr/bin/env bash
# Regression test for the destination-path validation in install-target-ca.sh.
# It extracts the real case statement so the test exercises production code.
set -euo pipefail

here=$(cd -- "$(dirname -- "$0")" && pwd)
script="$here/install-target-ca.sh"
block=$(sed -n '/^case .*dst.* in /p' "$script")
if [ -z "$block" ]; then
  echo "FAIL: could not extract destination validation from $script" >&2
  exit 1
fi

check() {
  path=$1
  expected=$2
  if (dst=$path; eval "$block") >/dev/null 2>&1; then
    actual=accept
  else
    actual=reject
  fi
  if [ "$actual" != "$expected" ]; then
    echo "FAIL: $path expected $expected, got $actual" >&2
    exit 1
  fi
}

check /etc/nimbusops-az01-ca.pem accept
check /etc/sub/dir/ca.pem accept
check /etc/../outside.pem reject
check /etc//outside.pem reject
echo PASS: destination validation accepts simple absolute paths and rejects traversal
