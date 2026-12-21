#!/usr/bin/env python3
"""Read-only sizing and explicit lifecycle SQL helpers (no production DDL)."""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
LIFECYCLE = ROOT/'deploy/timescaledb/lifecycle'
VIEWS = ('grid_1m','grid_15m','grid_daily','inverter_1m','inverter_15m')
TABLES = ('grid_telemetry','inverter_telemetry')


def definitions():
    text = (LIFECYCLE/'aggregates.sql').read_text()
    result = dict(re.findall(r'CREATE MATERIALIZED VIEW analytics\.(\w+)\nWITH [^\n]+ AS\n(.*?)\nWITH NO DATA;', text, re.S))
    if tuple(result) != VIEWS:
        raise ValueError('unexpected aggregate definitions')
    return result


def sizing_sql():
    queries = []
    for table in TABLES:
        queries.append(f"""SELECT json_build_object('table','{table}', 'rows',count(*),
 'first',min(observed_at),'last',max(observed_at),
 'span_s',extract(epoch FROM max(observed_at)-min(observed_at)),
 'bytes',public.hypertable_size('telemetry.{table}'),
 'chunks',(SELECT count(*) FROM timescaledb_information.chunks WHERE hypertable_schema='telemetry' AND hypertable_name='{table}'),
 'compressed_chunks',(SELECT count(*) FROM timescaledb_information.chunks WHERE hypertable_schema='telemetry' AND hypertable_name='{table}' AND is_compressed))
 FROM telemetry.{table};""")
    return "BEGIN READ ONLY; SET LOCAL statement_timeout='30s'; SET LOCAL lock_timeout='2s';\n"+'\n'.join(queries)+'\nROLLBACK;'


def sizing(sql, label):
    rows = [json.loads(line) for line in sql(sizing_sql()).splitlines()]
    if tuple(r['table'] for r in rows) != TABLES:
        raise RuntimeError('unexpected sizing result')
    for r in rows:
        # Do not expose source IDs, sample values or exact history endpoints in shared reports.
        n, b = int(r['rows']), int(r['bytes'])
        per = b/n if n else None
        cadence = 1 if r['table']=='grid_telemetry' else 30
        project = lambda days: round(per*86400/cadence*days) if per is not None else None
        result = dict(table=r['table'],rows=n,bytes=b,chunks=r['chunks'],compressed_chunks=r['compressed_chunks'],
                      span_s=float(r['span_s']) if r['span_s'] is not None else None,
                      bytes_per_row=round(per,2) if per is not None else None,
                      assumed_cadence_s=cadence, projected_90d_bytes=project(90),projected_365d_bytes=project(365),projected_1825d_bytes=project(1825))
        print(label+' '+json.dumps(result,sort_keys=True),flush=True)
    return rows


def compare_query(name):
    query = definitions()[name]
    return f"WITH raw AS ({query}), mat AS (SELECT * FROM analytics.{name}), diff AS ((SELECT * FROM raw EXCEPT ALL SELECT * FROM mat) UNION ALL (SELECT * FROM mat EXCEPT ALL SELECT * FROM raw)) SELECT count(*) FROM diff;"


def refresh_sql(name, start, end):
    if name not in VIEWS or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',start) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',end) or start>=end:
        raise ValueError('invalid refresh interval')
    # UTC bounds extended for Madrid day buckets. Call with complete UTC dates.
    return f"CALL public.refresh_continuous_aggregate('analytics.{name}', '{start} 00:00:00+00'::timestamptz, '{end} 00:00:00+00'::timestamptz);"
