#!/usr/bin/env python3
"""Bounded refresh worker; no schema changes or raw telemetry writes."""
import argparse, datetime as dt, json, pathlib, re, subprocess, sys, time, fcntl, os, hashlib
ROOT=pathlib.Path(__file__).resolve().parent
QUERY=(ROOT/'qualified.sql').read_text().rstrip('\n')
assert hashlib.sha256(QUERY.encode()).hexdigest()=='69bb763df8a9a89f5a3c3d308bd3b24e2e8e42921f14b0058583fef4e0349ffc'
def quote(s): return "'"+str(s).replace("'","''")+"'"
def render(source,zone,lo,hi):
    s=QUERY
    for k,v in {'$__timeFrom()':lo,'$__timeTo()':hi,'${zone:sqlstring}':zone,'${source:sqlstring}':source}.items(): s=s.replace(k,quote(v))
    if '$' in s: raise ValueError('unresolved SQL parameter')
    return s.rstrip(';')
def task_sql(t):
    source,zone,day,lo,hi,kind=(t[k] for k in ('source','zone','day','lo','hi','kind'))
    key=f"source_id={quote(source)} AND zone={quote(zone)} AND day={quote(day)}::date"
    prefix="SET ROLE vatiolens_energy_refresh; SET lock_timeout='100ms'; SET statement_timeout='15s'; SET TimeZone='UTC';\n"
    if kind=='historical':
        # Seed absent generations in a short autocommit, then compute in a new consistent snapshot.
        prefix+=f"INSERT INTO energy_cache.generation(source_id,zone,day) VALUES({quote(source)},{quote(zone)},{quote(day)}) ON CONFLICT DO NOTHING;\n"
    prefix+="BEGIN ISOLATION LEVEL REPEATABLE READ;\nSELECT pg_try_advisory_xact_lock(4108001) AS acquired \\gset\n\\if :acquired\n"
    if kind=='historical':
        prefix+=f"CREATE TEMP TABLE candidate ON COMMIT DROP AS SELECT g.rev,to_jsonb(a) AS row_data FROM ({render(source,zone,lo,hi)}) a JOIN energy_cache.generation g ON g.day=a.day WHERE g.{key.replace(' AND ',' AND g.')};\n"
        prefix+=f"INSERT INTO energy_cache.daily(source_id,zone,day,rev,algorithm,row_data) SELECT {quote(source)},{quote(zone)},{quote(day)},rev,'041c-r3',row_data FROM candidate ON CONFLICT(source_id,zone,day) DO UPDATE SET rev=excluded.rev,algorithm=excluded.algorithm,row_data=excluded.row_data;\nUPDATE energy_cache.generation SET rev=rev WHERE {key};\n"
    else:
        prefix+=f"INSERT INTO energy_cache.live_snapshot(source_id,zone,cutoff,snapshot_at,row_data) SELECT {quote(source)},{quote(zone)},{quote(hi)}::timestamptz,transaction_timestamp(),to_jsonb(a) FROM ({render(source,zone,lo,hi)}) a ON CONFLICT(source_id,zone) DO UPDATE SET cutoff=excluded.cutoff,snapshot_at=excluded.snapshot_at,row_data=excluded.row_data WHERE energy_cache.live_snapshot.cutoff<=excluded.cutoff;\n"
    return prefix+"COMMIT;\n\\echo REFRESH_PUBLISHED\n\\else\nROLLBACK;\n\\echo REFRESH_BUSY\n\\endif\n"
# At most one historical day per invocation; rotate through pending days.
# Limit the backlog search to configured start date and 366 days. No raw scan for discovery.
TASKS="""SET ROLE vatiolens_energy_refresh; SET statement_timeout='2s'; SET TimeZone='UTC';
WITH p AS (SELECT *, (now() AT TIME ZONE zone)::date AS today,now()-interval '2 minutes' AS cutoff FROM energy_cache.profile),
h AS (SELECT p.*,d::date AS day FROM p CROSS JOIN LATERAL generate_series(greatest(first_day,today-366)::timestamp,(today-1)::timestamp,interval '1 day') d
WHERE ((d+interval '1 day') AT TIME ZONE zone)<now()-interval '2 hours' AND NOT EXISTS(SELECT 1 FROM energy_cache.clean c WHERE c.source_id=p.source_id AND c.zone=p.zone AND c.day=d::date)),
selected AS (SELECT source_id AS source,zone,day,day::timestamp AT TIME ZONE zone AS lo,(day+1)::timestamp AT TIME ZONE zone AS hi,'historical' AS kind FROM h ORDER BY (ROW(day,source_id,zone) <= ROW({cursor_day}::date,{cursor_source}::text,{cursor_zone}::text)),day,source_id,zone LIMIT 1),
l AS (SELECT p.source_id AS source,p.zone,p.today AS day,p.today::timestamp AT TIME ZONE p.zone AS lo,p.cutoff AS hi,'live' AS kind FROM p LEFT JOIN energy_cache.live_snapshot s USING(source_id,zone) WHERE p.today>=p.first_day AND p.cutoff>p.today::timestamp AT TIME ZONE p.zone ORDER BY s.snapshot_at NULLS FIRST,p.source_id,p.zone LIMIT 1)
SELECT coalesce(json_agg(t),'[]'::json) FROM (SELECT * FROM l UNION ALL SELECT * FROM selected) t;
"""
def run(container,sql,timeout=22):
    return subprocess.run(['docker','exec','-i',container,'psql','-X','-qAt','-w','-v','ON_ERROR_STOP=1','-U','postgres','-d','vatiolens'],input=sql,text=True,capture_output=True,timeout=timeout)
def load_state(lock):
    lock.seek(0)
    raw=lock.read(4096)
    if not raw: return {'first':'historical','cursor':['0001-01-01','','']}
    try:
        s=json.loads(raw)
        assert s['first'] in ('live','historical') and len(s['cursor'])==3
        assert all(isinstance(v,str) for v in s['cursor'])
        dt.date.fromisoformat(s['cursor'][0]); return s
    except (ValueError, KeyError, TypeError, AssertionError):
        print('SCHEDULER_STATE_RESET',file=sys.stderr)
        return {'first':'historical','cursor':['0001-01-01','','']}
def save_state(lock,state):
    lock.seek(0); lock.truncate(); lock.write(json.dumps(state)); lock.flush(); os.fsync(lock.fileno())
def discovery(state):
    d,s,z=state['cursor']
    return TASKS.format(cursor_day=quote(d),cursor_source=quote(s),cursor_zone=quote(z))
def order_tasks(tasks,state):
    return sorted(tasks,key=lambda t:t['kind']!=state['first'])
def main():
    a=argparse.ArgumentParser(); a.add_argument('--container',required=True); a.add_argument('--lock',required=True); a.add_argument('--dry-run',action='store_true'); args=a.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',args.container): a.error('invalid container')
    os.umask(0o077)
    with open(args.lock,'a+') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: print('REFRESH_BUSY'); return 0
        state=load_state(lock)
        p=run(args.container,discovery(state))
        if p.returncode: print('DISCOVERY_FAILED',file=sys.stderr); return 1
        tasks=order_tasks(json.loads(p.stdout),state)
        if args.dry_run: print(json.dumps(tasks)); return 0
        state['first']='live' if state['first']=='historical' else 'historical'
        save_state(lock,state)
        deadline=time.monotonic()+40
        for t in tasks:
            if time.monotonic()+22>deadline: print('BUDGET_DEFERRED'); break
            if t['kind']=='historical':
                state['cursor']=[t['day'],t['source'],t['zone']]
                save_state(lock,state)
            try: p=run(args.container,task_sql(t))
            except subprocess.TimeoutExpired: print('REFRESH_TIMEOUT'); return 1
            if p.returncode:
                if 'could not serialize access' in p.stderr or 'lock timeout' in p.stderr or 'statement timeout' in p.stderr:
                    print('REFRESH_DEFERRED '+t['kind']); continue
                print('REFRESH_FAILED '+t['kind'],file=sys.stderr); return 1
            print(('REFRESH_PUBLISHED' if 'REFRESH_PUBLISHED' in p.stdout else 'REFRESH_BUSY')+' '+t['kind'])
        return 0
if __name__=='__main__': sys.exit(main())
