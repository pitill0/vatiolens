#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
cd -- "$(dirname -- "$0")"
D=(docker)
if [[ ${VATIOLENS_SUDO:-0} == 1 ]]; then D=(sudo docker); fi
C=("${D[@]}" compose --env-file .env -f compose.yaml -p "${VATIOLENS_PROJECT:-vatiolens-timescale}")
# A missing env with existing data requires manual recovery, not credential regeneration.
if [[ ! -e .env ]]; then
    if [[ -e data ]]; then echo 'BLOCKED: data directory exists without .env' >&2; exit 1; fi
    python3 - <<'PY'
import os,re,secrets
from pathlib import Path
values={
 'TIMESCALE_ADMIN_PASSWORD':secrets.token_hex(32),
 'TIMESCALE_WRITER_PASSWORD':secrets.token_hex(32),
 'TIMESCALE_IMAGE':os.getenv('VATIOLENS_TIMESCALE_IMAGE','timescale/timescaledb:2.32.2-pg17-oss'),
 'INGESTOR_IMAGE':os.getenv('VATIOLENS_INGESTOR_IMAGE','vatiolens/ingestor:037b1'),
 'TIMESCALE_CONTAINER':os.getenv('VATIOLENS_DB_CONTAINER','svc-timescaledb'),
 'INGESTOR_CONTAINER':os.getenv('VATIOLENS_INGESTOR_CONTAINER','svc-vatiolens-ingestor'),
 'MQTT_NETWORK':os.environ['VATIOLENS_BROKER_NETWORK'],
 'MQTT_URL':os.environ['VATIOLENS_BROKER_URL'],
 'MQTT_CLIENT_ID':os.environ['VATIOLENS_CLIENT_ID'],
 'MQTT_USER':os.getenv('VATIOLENS_BROKER_USER',''),
 'MQTT_PASSWORD':os.getenv('VATIOLENS_BROKER_PASSWORD',''),
}
if bool(values['MQTT_USER'])!=bool(values['MQTT_PASSWORD']): raise SystemExit('incomplete MQTT credentials')
for k,v in values.items():
 if not re.fullmatch(r'[A-Za-z0-9._:/@+%=-]*',v): raise SystemExit('unsupported character in bootstrap variable '+k+'; use a protected Compose env file with correct quoting')
# O_EXCL and mode 0600; no console output of values.
fd=os.open('.env',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as f:
 for k,v in values.items():f.write(k+'='+v+'\n')
PY
fi
[[ -f .env && ! -L .env && $(stat -c %a .env) == 600 ]] || { echo 'BLOCKED: .env must be a regular 0600 file'; exit 1; }
# config --quiet validates without echoing expanded credentials.
"${C[@]}" config --quiet
"${C[@]}" up -d --wait --wait-timeout 180 svc-timescaledb
# The role password is read by psql inside the dedicated DB container.
# Avoid reporting server statement text (may contain the password).
MIG_LOG=$(mktemp /tmp/vatiolens-sql-migration.XXXXXX)
if ! "${C[@]}" exec -T svc-timescaledb psql -X -U postgres -d vatiolens -v ON_ERROR_STOP=1 < migrations/001.sql > "$MIG_LOG" 2>&1; then
    echo "MIGRATION=FAIL (private local log: $MIG_LOG)" >&2; exit 1
fi
echo 'MIGRATION_001=PASS'
"${C[@]}" up -d --no-deps svc-vatiolens-ingestor
