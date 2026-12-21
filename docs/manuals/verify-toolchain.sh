#!/bin/sh
# Fail closed on any package drift. Invoked with sh; no installation in CI.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export LC_ALL=C.UTF-8
actual=$(mktemp)
trap 'rm -f "$actual"' EXIT HUP INT TERM
dpkg-query -W > "$actual"
printf '%s  %s\n' '7fd374db03096f423f7594ffda893071539c82c9d0e936c18db69627afd31464' "$here/toolchain-packages.txt" | sha256sum -c -
cmp "$actual" "$here/toolchain-packages.txt"
test "$(wc -l < "$actual")" -eq 458
printf '%s\n' 'DOCUMENTATION_TOOLCHAIN_LOCK=PASS packages=458'
