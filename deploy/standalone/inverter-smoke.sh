#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
D=(docker compose)
if [[ ${VATIOLENS_SUDO:-0} == 1 ]]; then D=(sudo docker compose); fi
if [[ -n ${VATIOLENS_PROJECT:-} ]]; then D+=(-p "$VATIOLENS_PROJECT"); fi
payload=$(python3 - <<'PY'
import datetime,json,uuid
names='battery_a battery_charge_daily_kwh battery_discharge_daily_kwh battery_soc_pct battery_temp_c battery_v battery_w grid_bought_daily_kwh grid_hz grid_sold_daily_kwh grid_v grid_w inverter_w load_daily_kwh load_w pv1_w pv2_w pv_daily_kwh'.split()
p=dict(source_id='standalone-probe',timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00','Z'),schema_version=1,message_id=uuid.uuid4().hex,quality='experimental',correlation='candidate-only',sign_convention='unverified',acquisition_mode='cooperative-live',values={k:float(i+1) for i,k in enumerate(names)})
print(json.dumps(p))
PY
)
stamp=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["timestamp_utc"])' <<< "$payload")
for attempt in $(seq 1 12); do
 python3 mqtt_probe.py publish-inverter-smoke <<< "$payload"
 sleep 2
 result=$("${D[@]}" exec -T influxdb2 sh -c 'exec influx query --org local --token "$DOCKER_INFLUXDB_INIT_ADMIN_TOKEN" --raw "$1"' sh "from(bucket: \"vatiolens\") |> range(start: -10m) |> filter(fn: (r) => r._measurement == \"inverter_telemetry\" and r.source_id == \"standalone-probe\" and r._time == time(v: \"$stamp\"))")
 if python3 -c 'import csv,sys,json; p=json.loads(sys.argv[1]); expected=p.pop("values"); expected.update({k:v for k,v in p.items() if k not in ("source_id","timestamp_utc")}); rows=[r for r in csv.DictReader(x for x in sys.stdin if x.strip() and not x.startswith("#")) if r.get("_field") and r["_field"]!="_field"]; fields={r["_field"]:r["_value"] for r in rows}; assert len(rows)==len(fields)==len(expected)==24; assert set(fields)==set(expected); assert all(float(fields[k])==float(v) if isinstance(v,(int,float)) else fields[k]==v for k,v in expected.items()); print("INVERTER_FIELDS_VERIFIED=24")' "$payload" <<< "$result" 2>/dev/null; then
  echo INVERTER_SMOKE=PASS
  exit 0
 fi
done
echo INVERTER_SMOKE=FAIL >&2
exit 1
