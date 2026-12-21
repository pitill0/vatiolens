#!/usr/bin/env bash
# Logical, transaction-consistent database dump. The password file is not printed.
set -Eeuo pipefail
umask 077
cd -- "$(dirname -- "$0")"
D=(docker)
if [[ ${VATIOLENS_SUDO:-0} == 1 ]]; then D=(sudo docker); fi
C=("${D[@]}" compose --env-file .env -f compose.yaml -p "${VATIOLENS_PROJECT:-vatiolens-timescale}")
mkdir -p backups
stamp=$(date -u +%Y%m%dT%H%M%SZ)
tmp=$(mktemp "backups/.${stamp}.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT
"${C[@]}" exec -T svc-timescaledb pg_dump -U postgres -d vatiolens -Fc > "$tmp"
[[ -s $tmp ]]
# Validate the dump's table of contents before making it visible to backup jobs.
"${C[@]}" exec -T svc-timescaledb pg_restore -l < "$tmp" >/dev/null
final="backups/vatiolens-${stamp}.dump"
ln -- "$tmp" "$final"
echo "BACKUP=$final"
