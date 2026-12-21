#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
D=(docker compose)
if [[ ${VATIOLENS_SUDO:-0} == 1 ]]; then D=(sudo docker compose); fi
if [[ -n ${VATIOLENS_PROJECT:-} ]]; then D+=(-p "$VATIOLENS_PROJECT"); fi
payload=$(python3 - <<'PY'
import json,datetime,hashlib,uuid
p=dict(schema_version=1,source_id='standalone-probe',window_start_elapsed_s=0,window_end_elapsed_s=1,timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00','Z'),sample_count=9,power_mean_w=360.0,power_min_w=360.0,power_max_w=360.0,power_last_w=360.0,positive_energy_estimate_wh=.1,negative_energy_estimate_wh=0,coverage_s=1,coverage_fraction=1,quality='valid',sign_convention='unverified',discontinuities=0)
p['message_id']=hashlib.sha256(json.dumps(p,separators=(',',':')).encode()).hexdigest()
print(json.dumps(p,separators=(',',':')))
PY
)
stamp=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["timestamp_utc"])' <<< "$payload")
source=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["source_id"])' <<< "$payload")
for attempt in $(seq 1 12); do
 python3 mqtt_probe.py publish-smoke <<< "$payload"
 sleep 2
 result=$("${D[@]}" exec -T influxdb2 sh -c 'exec influx query --org local --token "$DOCKER_INFLUXDB_INIT_ADMIN_TOKEN" --raw "$1"' sh "from(bucket: \"vatiolens\") |> range(start: -10m) |> filter(fn: (r) => r._measurement == \"grid_telemetry\" and r.source_id == \"$source\" and r._time == time(v: \"$stamp\"))")
 if python3 -c 'import csv,sys,json; rows=list(csv.DictReader(x for x in sys.stdin if x.strip() and not x.startswith("#"))); p=json.loads(sys.argv[1]); fields={r.get("_field"):r.get("_value") for r in rows if r.get("_field") and r.get("_field")!="_field"}; assert set(fields)==set(p)-{"source_id","timestamp_utc"}; assert len([r for r in rows if r.get("_field") and r.get("_field")!="_field"])==16; assert all((float(fields[k])==float(p[k]) if isinstance(p[k],(int,float)) else fields[k]==p[k]) for k in fields); print("FIELDS_VERIFIED=16")' "$payload" <<< "$result" 2>/dev/null; then
  echo "PROBE_SOURCE=$source"
  "${D[@]}" exec -T grafana wget -qO- http://127.0.0.1:3000/api/health
  echo
  echo SMOKE=PASS
  exit 0
 fi
done
echo 'SMOKE=FAIL' >&2
exit 1
