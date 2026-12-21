#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
umask 077
D=(docker compose)
if [[ ${VATIOLENS_SUDO:-0} == 1 ]]; then D=(sudo docker compose); fi
if [[ -n ${VATIOLENS_PROJECT:-} ]]; then D+=(-p "$VATIOLENS_PROJECT"); fi
if [[ ! -e .env ]]; then
 python3 - <<'PY'
import secrets,os
with open('.env','x') as f:
 for key in ('INFLUX_PASSWORD','INFLUX_ADMIN_TOKEN','GRAFANA_PASSWORD'):
  f.write(key+'='+secrets.token_hex(32)+'\n')
PY
fi
chmod 600 .env
# Existing installations retain their Influx/Grafana credentials.
python3 - <<'PYMQ'
import os, re, secrets
from pathlib import Path
p=Path('.env')
s=p.read_text()
keys=('GRID','INVERTER','TELEGRAF','SMOKE')
if Path('.mqtt-auth/passwords').exists() and any(not re.search(r'^MQTT_'+role+r'_PASSWORD=',s,re.M) for role in keys):
 raise SystemExit('Existing MQTT hash file but missing credentials; restore the matching backup')
for role in keys:
 key=f'MQTT_{role}_PASSWORD'
 matches=re.findall(r'^'+key+r'=(.*)$',s,re.M)
 if len(matches)>1 or (matches and not re.fullmatch(r'[0-9a-f]{64}',matches[0])):
  raise SystemExit('Invalid or duplicate MQTT secret: '+key)
with p.open('a') as f:
 for role in keys:
  key=f'MQTT_{role}_PASSWORD'
  matches=re.findall(r'^'+key+r'=(.*)$',s,re.M)
  if len(matches)>1 or (matches and not re.fullmatch(r'[0-9a-f]{64}',matches[0])):
   raise SystemExit('Invalid or duplicate MQTT secret: '+key)
  if not matches:
   f.write(('\n' if s and not s.endswith('\n') else '')+key+'='+secrets.token_hex(32)+'\n')
   s+='\n'
PYMQ
mkdir -p .mqtt-auth
chmod 700 .mqtt-auth
# Generate hashes in a short-lived container; do not pass passwords in host argv.
# Mount the directory only for this initialization step.
E=(docker)
if [[ ${VATIOLENS_SUDO:-0} == 1 ]]; then E=(sudo docker); fi
if [[ ! -e .mqtt-auth/passwords ]]; then
python3 - <<'PYMQ' | "${E[@]}" run --rm -i --user 0:0 --entrypoint sh -v "$PWD/.mqtt-auth:/auth" eclipse-mosquitto@sha256:a908c65cc8e67ec9d292ef27c2c0360dbaaee7eb1b935cdd194e67697f15dea1 -ec '
 umask 077
 tmp=/auth/passwords.new
 rm -f "$tmp"
 first=1
 while IFS= read -r user && IFS= read -r password; do
  if [ "$first" = 1 ]; then mosquitto_passwd -b -c "$tmp" "$user" "$password"; first=0
  else mosquitto_passwd -b "$tmp" "$user" "$password"; fi
 done
 test "$first" = 0
 chown 1883:1883 "$tmp"
 chmod 640 "$tmp"
 mv "$tmp" /auth/passwords
 chown 1883:1883 /auth/passwords
 chmod 640 /auth/passwords
'
from pathlib import Path
v=dict(x.split('=',1) for x in Path('.env').read_text().splitlines() if '=' in x and not x.startswith('#'))
for role in ('GRID','INVERTER','TELEGRAF','SMOKE'):
 print('vatiolens-'+role.lower()); print(v['MQTT_'+role+'_PASSWORD'])
PYMQ
fi
"${D[@]}" config --quiet
"${D[@]}" up -d --wait influxdb2
# Pass credentials via container environment, never print the token or auth JSON.
ix() { "${D[@]}" exec -T influxdb2 sh -c 'exec influx "$@" --token "$DOCKER_INFLUXDB_INIT_ADMIN_TOKEN"' sh "$@"; }
bucket=$(ix bucket list --org local --name vatiolens --json | python3 -c 'import json,sys; a=json.load(sys.stdin); assert len(a)==1; print(a[0]["id"])')
for role in write read; do
 key="INFLUX_${role^^}_TOKEN"
 if grep -q "^${key}=" .env; then continue; fi
 token=$(ix auth create --org local --description "vatiolens-${role}" "--${role}-bucket" "$bucket" --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
 printf '%s=%s\n' "$key" "$token" >> .env
 unset token
done
"${D[@]}" up -d --wait
printf 'BOOTSTRAP=PASS\nGrafana: http://127.0.0.1:13000 (admin; password in local .env)\n'
