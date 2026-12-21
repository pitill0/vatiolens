#!/usr/bin/env python3
"""Frozen, scoped Influx field export and insert-only SQL history reconciliation.
No external Python dependencies; raw evidence stays in a private local workspace.
"""
import argparse
import base64
import datetime as dt
import hashlib
import json
import math
import re
import subprocess as sp
import sys
import time
from pathlib import Path

import history_query_support as gate

NS = 10**9
STEP = 900*NS
TABLES = {t:(s, names) for t,s,_,_,names,_ in gate.SOURCES}
INTS = {'schema_version','sample_count','discontinuities'}
TEXT = {'message_id','quality','sign_convention','correlation','acquisition_mode'}
NULLABLE = {'power_mean_w','power_min_w','power_max_w','power_last_w'}
PREFIX = 'influxdb2_field_snapshot_v1'
MIGRATION = Path(__file__).resolve().parents[1]/'deploy/timescaledb/migrations/003.sql'


def need(ok, message):
    if not ok: raise RuntimeError(message)


def stamp(n, precision=9):
    sec, frac = divmod(n, NS)
    return dt.datetime.fromtimestamp(sec, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')+'.'+f'{frac:09d}'[:precision]+'Z'


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',',':'), ensure_ascii=True, allow_nan=False).encode('ascii')


def digest(data): return hashlib.sha256(data).hexdigest()


def convert(table, source, n, fields):
    names = TABLES[table][1]
    need(not(set(fields)-set(names)), 'unexpected Influx field')
    vals = {}
    for key in names:
        raw = fields.get(key)
        if raw is None or raw=='':
            need(table=='grid_telemetry' and key in NULLABLE,'missing required field: '+key)
            vals[key]=None
        elif key in TEXT:
            need('\x00' not in raw and len(raw)<=1024,'invalid text field: '+key)
            vals[key]=raw
        elif key in INTS:
            need(re.fullmatch(r'-?[0-9]+',raw) is not None,'invalid integer: '+key)
            vals[key]=int(raw)
            need(0<=vals[key]<2**63,'integer out of bounds: '+key)
        else:
            vals[key]=float(raw)
            need(math.isfinite(vals[key]),'nonfinite field: '+key)
    need(vals['schema_version']==1,'unsupported schema')
    need(re.fullmatch('[a-f0-9]{64}',vals['message_id']) is not None,'invalid message id')
    if table=='grid_telemetry':
        need(vals['window_end_elapsed_s']>vals['window_start_elapsed_s'] and 0<=vals['coverage_fraction']<=1 and min(vals['coverage_s'],vals['positive_energy_estimate_wh'],vals['negative_energy_estimate_wh'])>=0,'invalid grid bounds')
    snapshot={'kind':PREFIX,'measurement':table,'source_id':source,'observed_ns':str(n),'fields':vals}
    return dict(vals,observed_at=stamp(n,6),observed_ns=n,timestamp_utc=stamp(n),source_id=source,
                topic=f'vatiolens/v1/{source}/{table.removesuffix("_telemetry")}/telemetry',
                payload_sha256=digest(canonical(snapshot)),payload=snapshot,record_origin='influxdb2')


def flux(table,source,lo,hi):
    return f'from(bucket: "vatiolens") |> range(start: time(v: "{stamp(lo)}"), stop: time(v: "{stamp(hi)}")) |> filter(fn: (r) => r._measurement == "{table}" and r.source_id == "{source}")'


def collect(rows,table,source,lo,hi):
    points={}
    for row in rows:
        need(row.get('_measurement')==table and row.get('source_id')==source,'unexpected source identity')
        n=gate.ns(row['_time']); need(lo<=n<hi,'source timestamp outside batch')
        p=points.setdefault(n,{})
        name=row['_field']; need(name not in p,'duplicate Influx field at timestamp')
        p[name]=row['_value']
    return [convert(table,source,n,fields) for n,fields in sorted(points.items())]


def export(w, cutoff, lower=0, *, ctx):
    need(type(lower) is int and 0<=lower<cutoff, "invalid export lower bound")
    manifest={'cutoff_ns':cutoff,'batches':[],'sources':{}}
    for table,(source,names) in TABLES.items():
        q=flux(table,source,lower,cutoff)
        first=gate.query(ctx,q+' |> first()'); last=gate.query(ctx,q+' |> last()')
        need(first and last,'source history missing: '+table)
        lo=min(gate.ns(r['_time']) for r in first); end=max(gate.ns(r['_time']) for r in last)+1
        need(0<lo<end<=cutoff,'invalid historical bounds')
        need(end-lo<=100*86400*NS,'unexpected historical span; review retention')
        total=0; seq=0; actual_first=None; actual_last=None
        for start in range(lo,end,STEP):
            stop=min(start+STEP,end)
            rows=gate.query(ctx,flux(table,source,start,stop)+' |> keep(columns: ["_time", "_measurement", "source_id", "_field", "_value"])')
            records=collect(rows,table,source,start,stop)
            if records:
                if actual_first is None: actual_first=records[0]['observed_ns']
                actual_last=records[-1]['observed_ns']
                path=f'{table}-{seq:06d}.json'; data=canonical(records)
                (w/path).write_bytes(data)
                manifest['batches'].append({'file':path,'table':table,'count':len(records),'sha256':digest(data)})
                total+=len(records)
            seq+=1
            if seq%24==0: print(f'EXPORT_PROGRESS {table} windows={seq} points={total}',flush=True)
        need(total>0 and actual_first==lo and actual_last==end-1,'history bounds changed during export: '+table)
        manifest['sources'][table]={'source':source,'first_ns':lo,'last_ns':end-1,'points':total}
        print(f'EXPORT {table} windows={seq} points={total} first={stamp(lo)} last={stamp(end-1)}',flush=True)
    (w/'manifest.json').write_bytes(canonical(manifest))
    print('HISTORY_EXPORT=PASS',flush=True)
    return manifest


def psql(db, sql, timeout=90, *, engine):
    need(isinstance(engine, (tuple, list)) and bool(engine) and all(isinstance(x, str) and x for x in engine) and Path(engine[0]).name in ("docker", "podman"), "explicit Docker or Podman argv required")
    need(isinstance(db, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", db), "explicit database container required")
    p=sp.run(list(engine)+['exec','-i',db,'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-v','VERBOSITY=sqlstate','-v','SHOW_CONTEXT=never','-U','postgres','-d','vatiolens','-f','-'],input=sql.encode(),capture_output=True,timeout=timeout)
    lines=p.stdout.decode(errors='replace').splitlines()
    steps=[x for x in lines if re.fullmatch(r'HISTORY_SQL_STEP=[a-z_]+',x)]
    if p.returncode:
        # Never publish server error text, SQL, payloads, or row values.
        err=p.stderr.decode(errors='replace')
        states=re.findall(r'ERROR:\s+([0-9A-Z]{5})(?=\s|$)',err,re.M)
        loc=re.search(r'psql:<stdin>:(\d+):',err)
        state=states[-1] if states else 'UNKNOWN'
        step=steps[-1].split('=',1)[1] if steps else 'before_step'
        print(f'SQL_FAILURE step={step} sqlstate={state} line={loc[1] if loc else "unknown"}',flush=True)
        raise RuntimeError(f'psql failure db={db} rc={p.returncode} sqlstate={state} step={step}')
    return '\n'.join(x for x in lines if x not in steps).strip()


def migration(db, *, engine):
    psql(db,MIGRATION.read_text(),engine=engine)
    for table in TABLES:
        psql(db,f"SET lock_timeout='2s'; SET statement_timeout='60s'; ALTER TABLE telemetry.{table} VALIDATE CONSTRAINT record_origin_check;",engine=engine)
    need(psql(db,"SELECT count(*) FROM telemetry.schema_migrations WHERE version=3;",engine=engine)=='1','missing migration')
    print('MIGRATION_003=PASS',flush=True)


def batch_sql(table, data, write):
    names=TABLES[table][1]
    # All identifiers are fixed allowlists; the data literal uses a base64 alphabet.
    raw=base64.b64encode(data).decode('ascii')
    cols=['observed_at','observed_ns','timestamp_utc','source_id','topic','payload_sha256','payload','record_origin']+names
    colstr=','.join(cols)
    compare=[]
    for k in names:
        if k in TEXT or k in INTS: compare.append(f't.{k} IS DISTINCT FROM s.{k}')
        else:
            # A CASE expression gives explicit NULL semantics without nested OR groups.
            compare.append(f'(CASE WHEN t.{k} IS NULL OR s.{k} IS NULL '
                           f'THEN t.{k} IS DISTINCT FROM s.{k} '
                           f'ELSE abs(t.{k}-s.{k}) > greatest(1e-10,1e-10*greatest(abs(t.{k}),abs(s.{k}))) END)')
    mismatch=' OR '.join(compare+['t.observed_ns IS DISTINCT FROM s.observed_ns',"(t.record_origin='influxdb2' AND (t.payload_sha256 IS DISTINCT FROM s.payload_sha256 OR t.payload IS DISTINCT FROM s.payload))"])
    # Explicit time bounds help the planner exclude unrelated hypertable chunks.
    records=json.loads(data)
    need(bool(records),'empty batch')
    ns_values=[r['observed_ns'] for r in records]
    need(all(type(n) is int and 0<n<2**63 for n in ns_values),'invalid batch timestamps')
    bounds=f"t.observed_at BETWEEN '{stamp(min(ns_values),6)}'::timestamptz AND '{stamp(max(ns_values),6)}'::timestamptz"
    join='t.observed_at=s.observed_at AND t.source_id=s.source_id AND t.message_id=s.message_id AND '+bounds
    # Existing rows, including native MQTT rows, must match; never update them.
    body=rf"""BEGIN;
SET LOCAL lock_timeout='2s'; SET LOCAL statement_timeout='30s'; SET LOCAL timezone='UTC';
\echo HISTORY_SQL_STEP=stage
CREATE TEMP TABLE stage ON COMMIT DROP AS SELECT * FROM jsonb_populate_recordset(NULL::telemetry.{table},convert_from(decode('{raw}','base64'),'UTF8')::jsonb);
CREATE UNIQUE INDEX ON stage(observed_at,source_id,message_id);
ANALYZE stage;
"""
    if write:
        body+=rf"""\echo HISTORY_SQL_STEP=insert
INSERT INTO telemetry.{table} ({colstr}) SELECT {colstr} FROM stage WHERE true ON CONFLICT (observed_at,source_id,message_id) DO NOTHING;
\set history_inserted :ROW_COUNT
"""
    else: body+='\\set history_inserted 0\n'
    body+=rf"""\echo HISTORY_SQL_STEP=reconcile
DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM stage s LEFT JOIN telemetry.{table} t ON {join} WHERE t.message_id IS NULL OR {mismatch}) THEN RAISE EXCEPTION USING ERRCODE='PVA01', MESSAGE='history field mismatch or missing row'; END IF;
 IF EXISTS (SELECT 1 FROM stage s JOIN telemetry.{table} t ON t.observed_at=s.observed_at AND t.source_id=s.source_id AND t.observed_ns=s.observed_ns AND {bounds} WHERE t.message_id<>s.message_id) THEN RAISE EXCEPTION USING ERRCODE='PVA02', MESSAGE='history timestamp identity conflict'; END IF;
END; $$;
\echo HISTORY_SQL_STEP=count
SELECT json_build_object('inserted',:history_inserted::bigint,'matched',(SELECT count(*) FROM stage),'native',(SELECT count(*) FROM stage s JOIN telemetry.{table} t ON {join} WHERE t.record_origin='mqtt'),'imported',(SELECT count(*) FROM stage s JOIN telemetry.{table} t ON {join} WHERE t.record_origin='influxdb2'));
\echo HISTORY_SQL_STEP=finish
{'COMMIT' if write else 'ROLLBACK'};
"""
    return body


def validate_manifest(w, expected=None):
    manifest=json.loads((w/'manifest.json').read_bytes())
    need(set(manifest['sources'])==set(TABLES),'manifest source set mismatch')
    totals={t:0 for t in TABLES}; last={t:0 for t in TABLES}; first={}; seen=set()
    for t,(source,_) in TABLES.items():
        m=manifest['sources'][t]
        need(m['source']==source and 0<m['first_ns']<=m['last_ns']<manifest['cutoff_ns'],'manifest source scope mismatch')
    for b in manifest['batches']:
        t=b['table']; name=b['file']
        need(t in TABLES and re.fullmatch(re.escape(t)+r'-[0-9]{6}\.json',name) and name not in seen,'invalid batch path or duplicate')
        seen.add(name); path=w/name
        need(path.is_file() and not path.is_symlink(),'batch missing or symlink')
        data=path.read_bytes(); need(digest(data)==b['sha256'],'archive integrity failure')
        rows=json.loads(data); need(len(rows)==b['count'] and len(rows)>0,'batch count mismatch')
        source=TABLES[t][0]
        for r in rows:
            n=r['observed_ns']
            need(type(n) is int and last[t]<n<manifest['cutoff_ns'],'nonmonotonic or out-of-range timestamp')
            need(r['source_id']==source and r['record_origin']=='influxdb2' and r['observed_at']==stamp(n,6) and r['timestamp_utc']==stamp(n),'batch identity mismatch')
            snap=r['payload']
            need(snap=={'kind':PREFIX,'measurement':t,'source_id':source,'observed_ns':str(n),'fields':{k:r[k] for k in TABLES[t][1]}} and r['payload_sha256']==digest(canonical(snap)),'snapshot integrity mismatch')
            need(r['topic']==f'vatiolens/v1/{source}/{t.removesuffix("_telemetry")}/telemetry','batch topic mismatch')
            first.setdefault(t,n); last[t]=n
        totals[t]+=len(rows)
    for t,m in manifest['sources'].items():
        need(totals[t]==m['points'] and first.get(t)==m['first_ns'] and last[t]==m['last_ns'],'manifest totals or bounds mismatch')
    if expected is not None: need(totals==expected,'unexpected reused export counts')
    print('HISTORY_MANIFEST=PASS '+ ' '.join(f'{t}={n}' for t,n in totals.items()),flush=True)
    return manifest


def apply(w,db,write,expect_zero=False, *, engine):
    manifest=validate_manifest(w); sums={t:dict(inserted=0,matched=0,native=0,imported=0) for t in TABLES}
    for i,b in enumerate(manifest['batches']):
        t=b['table']; data=(w/b['file']).read_bytes()
        need(t in TABLES and digest(data)==b['sha256'],'archive integrity failure')
        try: result=json.loads(psql(db,batch_sql(t,data,write),engine=engine))
        except Exception:
            print(f'BATCH_FAILED {t} index={i} file={b["file"]}',flush=True); raise
        need(result['matched']==b['count'] and result['native']+result['imported']==b['count'],'batch reconciliation count mismatch')
        need(not expect_zero or result['inserted']==0,'idempotence failure')
        for k in sums[t]: sums[t][k]+=result[k]
        if (i+1)%24==0: print(f'RECONCILE_PROGRESS db={db} batches={i+1}',flush=True)
    for t,counts in sums.items():
        need(counts['matched']==manifest['sources'][t]['points'],'source totals mismatch')
        print(f'HISTORY {t} db={db} '+ ' '.join(f'{k}={v}' for k,v in counts.items())+' PASS',flush=True)
    return sums



if __name__ == "__main__":
    raise SystemExit("Historical site migration launcher is not distributed. See deploy/timescaledb/history.md for library scope.")
