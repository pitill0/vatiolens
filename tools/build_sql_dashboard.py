#!/usr/bin/env python3
"""Generate the SQL sibling of the reference energy dashboard (fail closed)."""
import argparse
import copy
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / 'deploy/standalone/dashboards/energy.json'
OUTPUT = ROOT / 'deploy/grafana-sql/energy.json'
DS = {'type': 'grafana-postgresql-datasource', 'uid': 'vatiolens-timescale-v1'}
META = {31: ('correlation', 'candidate-only'), 32: ('quality', 'experimental'),
        35: ('acquisition_mode', 'cooperative-live'), 36: ('sign_convention', 'unverified')}
LIVE = {2: 'pv1_w + pv2_w', 3: 'load_w', 4: 'battery_w', 5: 'power_mean_w',
        6: 'pv1_w', 7: 'pv2_w', 8: 'inverter_w', 9: 'battery_soc_pct'}
DAILY = dict(zip(range(11, 17), ('pv_daily_kwh', 'load_daily_kwh', 'grid_bought_daily_kwh',
                               'grid_sold_daily_kwh', 'battery_charge_daily_kwh', 'battery_discharge_daily_kwh')))
HISTORY = {18: [('pv1_w', 'PV1'), ('pv2_w', 'PV2'), ('load_w', 'Load')],
           19: [('power_mean_w', 'Eastron'), ('grid_w', 'Inverter grid')],
           20: [('battery_w', 'Battery'), ('inverter_w', 'Inverter')],
           22: [('battery_soc_pct', 'battery_soc_pct')], 23: [('battery_v', 'battery_v')],
           24: [('battery_a', 'battery_a')], 25: [('battery_temp_c', 'battery_temp_c')],
           26: [('grid_v', 'grid_v')], 27: [('grid_hz', 'grid_hz')],
           33: [('coverage_fraction', 'coverage_fraction')], 34: [('sample_count', 'sample_count')]}


def relation(flux):
    pairs = re.findall(r'r\._measurement == "([a-z_]+)" and r\.source_id == "([a-z0-9-]+)"', flux)
    if len(pairs) != 1 or pairs[0] not in [('grid_telemetry', 'grid-meter-01'), ('inverter_telemetry', 'inverter-01')]:
        raise ValueError('unsupported source filter')
    return pairs[0]


def sql_for(pid, index, flux):
    table, source = relation(flux)
    rel = 'telemetry.' + table
    where = f"source_id = '{source}'"
    fields = re.findall(r'r\._field == "([a-z0-9_]+)"', flux)
    if pid in HISTORY:
        field, alias = HISTORY[pid][index]
        if fields != [field] or 'fn: mean, createEmpty: true' not in flux:
            raise ValueError('unexpected historical contract')
        # End-labelled bins (Flux default), with explicit NULLs for empty bins.
        # Bound generated points even for long dashboard ranges.
        return f'''WITH bounds AS (
  SELECT ($__timeFrom())::timestamptz AS lo, ($__timeTo())::timestamptz AS hi
), settings AS (
  SELECT lo, hi, greatest(1000::bigint, $__interval_ms::bigint,
         ceil(extract(epoch FROM hi-lo)*1000/1500)::bigint) * interval '1 millisecond' AS step
  FROM bounds WHERE hi > lo
), bins AS (
  SELECT generate_series(date_bin(step, lo, timestamptz '1970-01-01 UTC'),
         date_bin(step, hi-interval '1 microsecond', timestamptz '1970-01-01 UTC'), step) AS bucket,
         step, hi FROM settings
), means AS (
  SELECT date_bin(s.step, t.observed_at, timestamptz '1970-01-01 UTC') AS bucket,
         avg(t.{field})::double precision AS value
  FROM {rel} t CROSS JOIN settings s
  WHERE t.{where} AND t.observed_at >= s.lo AND t.observed_at < s.hi
  GROUP BY 1
)
SELECT least(b.bucket+b.step,b.hi) AS time, m.value AS "{alias}"
FROM bins b LEFT JOIN means m USING (bucket) ORDER BY time'''
    if index != 0:
        raise ValueError('unexpected stat target')
    if pid in LIVE:
        expr = LIVE[pid]; expected = expr.split(' + '); start = "now() - interval '2 minutes'"
    elif pid in DAILY:
        expr = DAILY[pid]; expected = [expr]; start = "date_trunc('day', now(), 'Europe/Madrid')"
    elif pid in (29, 30):
        expected = ['power_mean_w' if pid == 29 else 'battery_soc_pct']
        expr = '(extract(epoch FROM now()) * 1000000000 - observed_ns) / 1000000000.0'
        start = "now() - interval '5 minutes'"
    elif pid in META:
        field, label = META[pid]; expected = [field]
        expr = f"CASE WHEN {field} = '{label}' THEN 1 ELSE 2 END"
        start = "now() - interval '2 minutes'"
    else:
        raise ValueError(f'unknown panel {pid}')
    if fields != expected or '|> last()' not in flux:
        raise ValueError(f'unexpected stat contract {pid}: {fields}')
    required = ' AND '.join(f'{f} IS NOT NULL' for f in expected)
    return f'''SELECT observed_at AS time, ({expr})::double precision AS value
FROM {rel}
WHERE {where} AND observed_at >= {start} AND observed_at < now()
  AND {required}
ORDER BY observed_at DESC, observed_ns DESC, message_id DESC LIMIT 1'''


def build(original):
    result = copy.deepcopy(original)
    result.update(uid='vatiolens-energy-sql-v1', title='VatioLens — Energy overview (TimescaleDB)',
                  version=2, description=original['description'] + ' Primary SQL dashboard; historical imports retain explicit provenance.')
    result['tags'] = list(dict.fromkeys(original['tags'] + ['timescaledb']))
    # The existing diagnostics link targets an Influx-only dashboard; keep it out of the SQL candidate.
    result['links'] = []
    count = 0
    for p in result['panels']:
        targets = p.get('targets', [])
        if not targets:
            if p['type'] != 'row': raise ValueError('missing panel targets')
            continue
        p['datasource'] = DS.copy()
        for i, t in enumerate(targets):
            raw = sql_for(p['id'], i, t['query'])
            p['targets'][i] = {'refId': t['refId'], 'datasource': DS.copy(), 'editorMode': 'code',
                               'format': 'time_series', 'rawQuery': True, 'rawSql': raw}
            count += 1
    if count != 35 or len(result['panels']) != 36:
        raise ValueError('unexpected reference dashboard layout')
    return result


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--check', action='store_true'); args = ap.parse_args()
    generated = json.dumps(build(json.loads(ORIGINAL.read_text())), indent=2, ensure_ascii=False) + '\n'
    if args.check:
        if OUTPUT.read_text() != generated: raise SystemExit('SQL dashboard differs from generated reference')
    else: OUTPUT.write_text(generated)
    print('SQL_DASHBOARD_GENERATOR=PASS panels=31 targets=35')


if __name__ == '__main__': main()
