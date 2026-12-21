#!/usr/bin/env python3
"""Bounded Apache-compatible rollups; no raw deletion or automatic sealing."""
import argparse
import datetime as dt
import os
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

from backup import DB, need, private_dir

HERE=Path(__file__).resolve().parent
VIEWS=('grid_1m','grid_15m','grid_daily','inverter_1m','inverter_15m')
TZ=ZoneInfo('Europe/Madrid')


def definitions():
    result=dict(re.findall(r'CREATE MATERIALIZED VIEW analytics\.(\w+)\nWITH [^\n]+ AS\n(.*?)\nWITH NO DATA;', (HERE/'aggregates.sql').read_text(), re.S))
    need(tuple(result)==VIEWS,'canonical aggregate definitions changed')
    return result


def bounds(day):
    need(type(day) is dt.date,'expected calendar date')
    return tuple(dt.datetime.combine(d,dt.time.min,TZ).astimezone(dt.timezone.utc).isoformat() for d in (day,day+dt.timedelta(days=1)))


def predicate(day, column='observed_at'):
    need(column in ('observed_at','bucket'),'invalid time column')
    lo,hi=bounds(day)
    return f"{column} >= '{lo}'::timestamptz AND {column} < '{hi}'::timestamptz"


def query(name,day):
    q=definitions()[name]
    need(q.count('\nGROUP BY ')==1,'canonical query shape changed')
    return q.replace('\nGROUP BY ', '\nWHERE '+predicate(day)+'\nGROUP BY ')


GUARD="""DO $$ BEGIN
 IF current_database() <> 'vatiolens' OR current_setting('timescaledb.license',true) IS DISTINCT FROM 'apache' OR
 (SELECT array_agg(version ORDER BY version) FROM telemetry.schema_migrations) IS DISTINCT FROM ARRAY[1,2,3] THEN
 RAISE EXCEPTION 'VatioLens Apache schema 3 required'; END IF;
END $$;"""
PREFIX="BEGIN ISOLATION LEVEL REPEATABLE READ; SET LOCAL timezone='UTC'; SET LOCAL lock_timeout='3s'; SET LOCAL statement_timeout='120s';\n"+GUARD+"\nSELECT pg_advisory_xact_lock(741821, 1);\n"


def init_sql():
    lines=[PREFIX,'CREATE SCHEMA analytics_oss;','REVOKE ALL ON SCHEMA analytics_oss FROM PUBLIC;', 'GRANT USAGE ON SCHEMA analytics_oss TO vatiolens_reader;', 'CREATE TABLE analytics_oss.sealed_days(day date PRIMARY KEY, sealed_at timestamptz NOT NULL DEFAULT now());']
    for name,q in definitions().items():
        lines += [f'CREATE TABLE analytics_oss.{name} AS {q} WITH NO DATA;',f'CREATE INDEX ON analytics_oss.{name}(bucket);',f'REVOKE ALL ON analytics_oss.{name} FROM PUBLIC;',f'GRANT SELECT ON analytics_oss.{name} TO vatiolens_reader;']
    return '\n'.join(lines+[(HERE/'monitor_oss_grants.sql').read_text(),'COMMIT;'])


def refresh_sql(day):
    need(day<dt.datetime.now(TZ).date(),'only completed Madrid calendar days may be refreshed')
    lines=[PREFIX, f"DO $$ BEGIN IF EXISTS (SELECT FROM analytics_oss.sealed_days WHERE day='{day}') THEN RAISE EXCEPTION 'sealed archive day: rehydrate before refresh'; END IF; END $$;"]
    for name in VIEWS:
        lines.extend([f'DELETE FROM analytics_oss.{name} WHERE '+predicate(day,'bucket')+';', f'INSERT INTO analytics_oss.{name} '+query(name,day)+';'])
    return '\n'.join(lines+['COMMIT;'])


def compare_sql(name,day):
    return f"WITH raw AS ({query(name,day)}), mat AS (SELECT * FROM analytics_oss.{name} WHERE {predicate(day,'bucket')}), diff AS ((SELECT * FROM raw EXCEPT ALL SELECT * FROM mat) UNION ALL (SELECT * FROM mat EXCEPT ALL SELECT * FROM raw)) SELECT count(*) FROM diff;"


def refresh(db,day):
    db.sql(refresh_sql(day))
    print(f'OSS_ROLLUP_REFRESH=PASS day={day}',flush=True)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--container',required=True);p.add_argument('--log-dir',required=True,type=Path);p.add_argument('--sudo',action='store_true')
    g=p.add_mutually_exclusive_group(required=True);g.add_argument('--init',action='store_true');g.add_argument('--day',type=dt.date.fromisoformat);g.add_argument('--recent-days',type=int,choices=range(1,8))
    a=p.parse_args();db=DB(a.container,private_dir(a.log_dir)/'rollup-private.log',a.sudo)
    if a.init:db.sql(init_sql());print('OSS_ROLLUP_INIT=PASS');return
    days=[a.day] if a.day else [dt.datetime.now(TZ).date()-dt.timedelta(days=n) for n in range(a.recent_days,0,-1)]
    for day in days:refresh(db,day)

if __name__=='__main__':
    try:main()
    except (RuntimeError,ValueError,OSError) as exc:print('OSS_ROLLUP=FAIL '+type(exc).__name__,file=sys.stderr);sys.exit(1)
