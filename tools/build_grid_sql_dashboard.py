#!/usr/bin/env python3
"""Translate the canonical grid diagnostics dashboard, fail closed on changed Flux."""
import argparse
import copy
import json
from build_sql_dashboard import ROOT, DS, relation

ORIGINAL=ROOT/'deploy/standalone/dashboards/grid.json'
OUTPUT=ROOT/'deploy/grafana-sql/grid.json'
UID='vatiolens-grid-sql-v1'
FIELDS={1:('power_last_w',),2:('power_mean_w',),3:('power_min_w',),4:('power_max_w',),5:('power_mean_w','power_min_w','power_max_w'),6:('positive_energy_estimate_wh',),7:('negative_energy_estimate_wh',),8:('positive_energy_estimate_wh','negative_energy_estimate_wh'),9:('coverage_fraction',),10:('sample_count',),11:('discontinuities',),12:('power_mean_w',),13:('power_mean_w',)}
OPS={1:' |> last()',2:' |> mean()',3:' |> min()',4:' |> max()',6:' |> sum() |> map(fn: (r) => ({r with _value: r._value / 1000.0}))',7:' |> sum() |> map(fn: (r) => ({r with _value: r._value / 1000.0}))',11:' |> sum()',12:' |> count()',13:' |> last() |> map(fn: (r) => ({r with _value: float(v: int(v: now()) - int(v: r._time)) / 1000000000.0}))'}


def sql_for(pid,idx,flux):
    field=FIELDS[pid][idx]
    prefix='from(bucket: "vatiolens") |> range(start: v.timeRangeStart, stop: v.timeRangeStop) |> filter(fn: (r) => r._measurement == "grid_telemetry" and r.source_id == "grid-meter-01") |> filter(fn: (r) => r._field == "'+field+'")'
    if relation(flux)!=('grid_telemetry','grid-meter-01') or flux!=prefix+OPS.get(pid,''):
        raise ValueError('unexpected grid Flux contract')
    where=f"FROM telemetry.grid_telemetry WHERE source_id = 'grid-meter-01' AND observed_at >= ($__timeFrom())::timestamptz AND observed_at < ($__timeTo())::timestamptz AND {field} IS NOT NULL"
    order=' ORDER BY observed_at DESC, observed_ns DESC, message_id DESC LIMIT 1'
    if pid in (1,13):
        expr=field if pid==1 else '(extract(epoch FROM now()) * 1000000000 - observed_ns) / 1000000000.0'
        return f'SELECT observed_at AS time, ({expr})::double precision AS value {where}{order}'
    if pid in (5,8,9,10):
        return f'SELECT observed_at AS time, {field}::double precision AS "{field}" {where} ORDER BY observed_at, observed_ns, message_id'
    op={2:'avg',3:'min',4:'max',6:'sum',7:'sum',11:'sum',12:'count'}[pid]
    expr=f'{op}({field})'+('/1000.0' if pid in (6,7) else '')
    return f'SELECT ($__timeTo())::timestamptz AS time, ({expr})::double precision AS value {where}'


def build(original):
    obj=copy.deepcopy(original)
    obj.update(uid=UID,title='VatioLens — Grid monitoring (TimescaleDB)',version=1)
    obj['tags']=list(dict.fromkeys(obj['tags']+['timescaledb']))
    if [p['id'] for p in obj['panels']]!=list(FIELDS):raise ValueError('grid panel layout changed')
    for p in obj['panels']:
        p['datasource']=DS.copy()
        if len(p['targets'])!=len(FIELDS[p['id']]):raise ValueError('grid target count changed')
        for i,t in enumerate(p['targets']):
            p['targets'][i]={'refId':t['refId'],'datasource':DS.copy(),'editorMode':'code','format':'time_series','rawQuery':True,'rawSql':sql_for(p['id'],i,t['query'])}
    return obj


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--check',action='store_true');a=ap.parse_args()
    text=json.dumps(build(json.loads(ORIGINAL.read_text())),indent=2,ensure_ascii=False)+'\n'
    if a.check:
        if OUTPUT.read_text()!=text:raise SystemExit('grid SQL dashboard differs from generated reference')
    else:OUTPUT.write_text(text)
    print('GRID_SQL_DASHBOARD_GENERATOR=PASS panels=13 targets=16')

if __name__=='__main__':main()
