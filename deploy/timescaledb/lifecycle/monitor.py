#!/usr/bin/env python3
"""Read-only health checks, optional Kuma push and non-destructive backup ticks."""
import argparse
import datetime as dt
import fcntl
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import time
import urllib.parse as url
import urllib.request as request

import backup as b
import archive as a
import health as h
from monitor_identity import MonitorDB, private_text

UTC = dt.timezone.utc
SOURCES = {'grid_telemetry': ('grid-meter-01', 30, 10),
           'inverter_telemetry': ('inverter-01', 120, 120)}
PREFIX = "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL timezone='UTC'; SET LOCAL statement_timeout='5s'; SET LOCAL lock_timeout='2s';\n"


def query(db, sql):
    return json.loads(db.sql(PREFIX+sql+'; ROLLBACK;'))


def telemetry_sql(table, source):
    b.need(table in SOURCES and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,62}', source), 'invalid telemetry selection')
    # Indexed latest observation and a bounded ten-minute continuity window.
    return f"""WITH recent AS (SELECT DISTINCT observed_at FROM telemetry.{table}
 WHERE source_id='{source}' AND observed_at>=now()-interval '10 minutes' AND observed_at<=now()),
 gaps AS (SELECT extract(epoch FROM observed_at-lag(observed_at) OVER (ORDER BY observed_at)) AS gap FROM recent)
 SELECT json_build_object('age_s', (SELECT extract(epoch FROM now()-observed_at) FROM telemetry.{table} WHERE source_id='{source}' ORDER BY observed_at DESC LIMIT 1),
 'samples_10m',(SELECT count(*) FROM recent),'max_gap_s',(SELECT max(gap) FROM gaps),
 'bytes', public.hypertable_size('telemetry.{table}'))"""


def fresh(age, limit):
    return type(age) in (float, int) and math.isfinite(age) and -5 <= age <= limit


def latest_backup(root, *, verify_hash=False, now=None):
    root = Path(root)
    if not root.exists(): return None
    root = b.private_dir(root)
    candidates = sorted(p for p in root.iterdir() if re.fullmatch(r'vatiolens-\d{8}T\d{6}Z-[a-zA-Z0-9_]+', p.name))
    if not candidates: return None
    path = candidates[-1]
    b.need(path.is_dir() and not path.is_symlink() and path.stat().st_mode & 0o077 == 0, 'invalid backup directory')
    for name in ('manifest.json','database.dump'):
        f = path/name
        b.need(f.is_file() and not f.is_symlink() and f.stat().st_mode & 0o077 == 0, 'invalid backup file')
    m = b.verify(path) if verify_hash else json.loads((path/'manifest.json').read_text())
    b.need(m['format']==1 and m['bytes']>0 and (path/'database.dump').stat().st_size==m['bytes'] and re.fullmatch('[a-f0-9]{64}',m['sha256']), 'invalid backup metadata')
    stamp = dt.datetime.fromisoformat(m['created_utc'])
    b.need(stamp.tzinfo is not None, 'backup timestamp lacks timezone')
    age = ((now or dt.datetime.now(UTC))-stamp).total_seconds()
    b.need(age>=-5, 'backup timestamp in future')
    return {'age_s':round(age,2),'bytes':m['bytes'],'integrity':'sha256' if verify_hash else 'metadata-only'}


def backup_tick(db, root, interval_hours=24, minimum_free=2*1024**3):
    b.need(0 < interval_hours <= 24*30 and minimum_free>=0, 'invalid schedule')
    root = b.private_dir(root)
    fd = os.open(root/'.schedule.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        last = latest_backup(root,verify_hash=True)
        if last and last['age_s'] < interval_hours*3600:
            print('BACKUP_TICK=SKIP reason=not-due',flush=True);return False
        b.need(shutil.disk_usage(root).free>=minimum_free,'insufficient backup filesystem space')
        b.create(db,root)
        print('BACKUP_TICK=CREATED',flush=True);return True
    finally: os.close(fd)


def lifecycle(db, edition):
    result = query(db,"SELECT json_build_object('oss',(SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='analytics_oss' AND c.relkind='r' AND c.relname IN ('grid_1m','grid_15m','grid_daily','inverter_1m','inverter_15m','sealed_days')), 'native',(SELECT count(*) FROM timescaledb_information.continuous_aggregates WHERE view_schema='analytics'))")
    if result['oss']==6:
        result['sealed_days']=query(db,'SELECT to_json(count(*)) FROM analytics_oss.sealed_days')
        result['oss_latest']={v:query(db,f"SELECT coalesce(to_json(max(bucket)),'null'::json) FROM analytics_oss.{v}") for v in b.VIEWS}
    if edition=='timescale':
        result['jobs']=query(db,"""SELECT coalesce(json_agg(json_build_object('id',j.job_id,'scheduled',j.scheduled,'kind',j.proc_name,'last_status',s.last_run_status,'successes',coalesce(s.total_successes,0),'failures',coalesce(s.total_failures,0),'last_success_age_s',CASE WHEN isfinite(s.last_successful_finish) THEN extract(epoch FROM now()-s.last_successful_finish) END,'interval_s',extract(epoch FROM j.schedule_interval)) ORDER BY j.job_id),'[]'::json) FROM timescaledb_information.jobs j LEFT JOIN timescaledb_information.job_stats s USING(job_id) WHERE j.proc_name IN ('policy_refresh_continuous_aggregate','policy_compression')""")
    return result


def archives(root, verify_hash):
    if root is None: return {'configured':False}
    root=Path(root)
    if not root.exists(): return {'configured':True,'bundles':0,'verified':0}
    # Check every published archive only on explicit integrity scans. No pruning.
    root=b.private_dir(root);count=verified=0;days=set()
    for p in sorted(root.iterdir()):
        if not re.fullmatch(r'(grid|inverter)_telemetry-\d{4}-\d{2}-\d{2}-[A-Za-z0-9_]+',p.name):continue
        b.need(p.is_dir() and not p.is_symlink() and p.stat().st_mode & 0o077==0,'invalid archive directory')
        count+=1
        if verify_hash:
            m=a.verify(p);verified+=1;days.add((m['table'],m['day']))
    return {'configured':True,'bundles':count,'verified':verified,'complete_day_pairs':sum((b.TABLES[0],d) in days and (b.TABLES[1],d) in days for d in {d for _,d in days}) if verify_hash else None}


def collect(db, root, sources=None, backup_hours=30, min_free=2*1024**3,
            verify_hash=False, archive_root=None, require_oss=False, require_jobs=False, services=()):
    report={'checks':{},'metrics':{}}; checks=report['checks']; metrics=report['metrics']
    unknown=set(); services=tuple(services)
    def run(name, fn):
        try:fn()
        except Exception as exc:
            # Never include SQL, payloads, credentials or URLs in the report.
            checks[name]='FAIL';metrics[name+'_error']=type(exc).__name__
            unknown.add(name)
            if name in SOURCES: unknown.add(name+'_continuity')
            if name=='lifecycle': unknown.update(('oss','jobs'))
    def database():
        meta=query(db,"SELECT json_build_object('database',current_database(),'schema',(SELECT array_agg(version ORDER BY version) FROM telemetry.schema_migrations),'edition',current_setting('timescaledb.license'),'version',(SELECT extversion FROM pg_extension WHERE extname='timescaledb'),'bytes',pg_database_size(current_database()))")
        metrics['database']=meta
        valid=meta['database']=='vatiolens' and meta['schema']==[1,2,3] and meta['edition'] in ('apache','timescale')
        valid=valid and (not isinstance(db,MonitorDB) or meta['edition']=='apache')
        checks['database']='PASS' if valid else 'FAIL'
        if not valid: metrics['database_error']='RuntimeError'
    run('database',database)
    for table,(source,limit,gap) in SOURCES.items():
        def measure():
            v=query(db,telemetry_sql(table,(sources or {}).get(table,source)));metrics[table]=v
            checks[table]='PASS' if fresh(v['age_s'],limit) else 'FAIL'
            checks[table+'_continuity']='PASS' if v['samples_10m']>=2 and v['max_gap_s'] is not None and v['max_gap_s']<=gap else 'WARN'
        run(table,measure)
    def space():
        # Measure the actual PGDATA filesystem in the container, not the host root.
        directory=db.data_directory() if isinstance(db,MonitorDB) else db.sql(PREFIX+'SHOW data_directory; ROLLBACK;')
        b.need(directory.startswith('/') and '\n' not in directory,'invalid PGDATA')
        line=db.exec('df','-Pk',directory,timeout=10).decode().splitlines()[-1].split()
        free=int(line[3])*1024; backup_free=shutil.disk_usage(root if Path(root).exists() else Path(root).parent).free
        metrics['disk']={'database_free_bytes':free,'backup_free_bytes':backup_free}
        checks['disk']='PASS' if min(free,backup_free)>=min_free else 'FAIL'
    run('disk',space)
    def backups():
        last=latest_backup(root,verify_hash=verify_hash);metrics['backup']=last
        checks['backup']='PASS' if last and last['age_s']<=backup_hours*3600 else 'FAIL'
    run('backup',backups)
    def life():
        v=lifecycle(db,metrics['database']['edition']);metrics['lifecycle']=v
        checks['oss']='PASS' if v['oss']==6 else ('NOT_CONFIGURED' if v['oss']==0 and not require_oss else 'FAIL')
        if v['oss']==6:
            ages=[(dt.datetime.now(UTC)-dt.datetime.fromisoformat(x)).total_seconds() if x else math.inf for x in v['oss_latest'].values()]
            if any(not fresh(x,3*86400) for x in ages):checks['oss']='FAIL'
        jobs=v.get('jobs',[])
        checks['jobs']='NOT_CONFIGURED' if not jobs and not require_jobs and not v['native'] else ('PASS' if v['native']==5 and len(jobs)==7 and all(j['scheduled'] and j['last_status']=='Success' and j['successes']>0 and fresh(j['last_success_age_s'], max(3600, 3*j['interval_s'])) for j in jobs) else 'FAIL')
    run('lifecycle',life)
    def archive_check():
        v=archives(archive_root,verify_hash);metrics['archives']=v
        checks['archives']='PASS' if v['configured'] and v['bundles']>0 else ('WARN' if v['configured'] else 'NOT_CONFIGURED')
    run('archives',archive_check)
    for index,name in enumerate(services):
        key=f'service_{index+1}'
        def service():
            service_db=b.DB(name,db.log,db.d[0]=='sudo')
            result=json.loads(service_db.run(['inspect',name]))
            b.need(len(result)==1,'unexpected service inspection')
            info=result[0];state=info['State']
            b.need(type(state['Running']) is bool,'invalid running state')
            if not state['Running']:
                checks[key]='FAIL';metrics[key+'_error']='RuntimeError';return
            health=state.get('Health',{}).get('Status')
            metrics[key]={'health':health,'restarts':info['RestartCount']};checks[key]='PASS' if health in (None,'healthy') else 'FAIL'
        run(key,service)
    report['healthy']=not any(v=='FAIL' for v in checks.values())
    report['health']=h.evaluate(checks,unknown=unknown,services=services,require_oss=require_oss,
                                require_jobs=require_jobs,archive_configured=archive_root is not None)
    return report


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def push(path, healthy, allow_http=False):
    u=url.urlsplit(private_text(path))
    b.need(u.scheme in (('https','http') if allow_http else ('https',)) and u.hostname and not u.username and not u.password and not u.fragment and not u.query and re.fullmatch(r'/api/push/[A-Za-z0-9_-]+',u.path),'invalid Kuma push URL')
    target=url.urlunsplit(u._replace(query=url.urlencode({'status':'up' if healthy else 'down','msg':'VatioLens OK' if healthy else 'VatioLens health check failed','ping':''})))
    opener=request.build_opener(request.ProxyHandler({}),NoRedirect())
    with opener.open(target,timeout=10) as response:
        b.need(response.status==200 and json.loads(response.read(4096)).get('ok') is True,'push rejected')


def schedule(db, root, interval_hours, minimum_free, poll_seconds, max_ticks=0):
    b.need(1 <= poll_seconds <= 86400 and max_ticks>=0,'invalid scheduler settings')
    ticks=0
    while True:
        backup_tick(db,root,interval_hours,minimum_free);ticks+=1
        if max_ticks and ticks>=max_ticks:return
        time.sleep(poll_seconds)


def main():
    os.umask(0o077);p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=('check','backup-if-due','schedule'));p.add_argument('--container',required=True);p.add_argument('--backup-dir',required=True,type=Path);p.add_argument('--log-dir',required=True,type=Path);p.add_argument('--sudo',action='store_true');p.add_argument('--grid-source',default=SOURCES[b.TABLES[0]][0]);p.add_argument('--inverter-source',default=SOURCES[b.TABLES[1]][0]);p.add_argument('--backup-hours',type=float,default=30);p.add_argument('--interval-hours',type=float,default=24);p.add_argument('--minimum-free-gib',type=float,default=2);p.add_argument('--verify-integrity',action='store_true');p.add_argument('--archive-dir',type=Path);p.add_argument('--require-oss',action='store_true');p.add_argument('--require-jobs',action='store_true');p.add_argument('--service',action='append',default=[]);p.add_argument('--poll-seconds',type=int,default=3600);p.add_argument('--max-ticks',type=int,default=0);p.add_argument('--push-url-file',type=Path);p.add_argument('--allow-http-push',action='store_true');p.add_argument('--sql-password-file',type=Path);args=p.parse_args()
    try:
        b.need(math.isfinite(args.minimum_free_gib) and args.minimum_free_gib>=0 and math.isfinite(args.backup_hours) and args.backup_hours>0,'invalid thresholds')
        b.need(args.sql_password_file is None or (args.mode=='check' and not args.require_jobs),'restricted SQL identity is check-only and Apache-only')
        log=b.private_dir(args.log_dir)/'monitor-private.log'
        db=MonitorDB(args.container,log,args.sql_password_file,args.sudo) if args.sql_password_file else b.DB(args.container,log,args.sudo)
        minimum=int(args.minimum_free_gib*1024**3)
        if args.mode=='schedule':schedule(db,args.backup_dir,args.interval_hours,minimum,args.poll_seconds,args.max_ticks);return 0
        if args.mode=='backup-if-due':backup_tick(db,args.backup_dir,args.interval_hours,minimum);return 0
        report=collect(db,args.backup_dir,dict(zip(b.TABLES,(args.grid_source,args.inverter_source))),args.backup_hours,minimum,args.verify_integrity,args.archive_dir,args.require_oss,args.require_jobs,args.service)
        print(json.dumps(report,sort_keys=True,allow_nan=False),flush=True)
        if args.push_url_file:push(args.push_url_file,report['healthy'],args.allow_http_push)
        return 0 if report['healthy'] else 1
    except Exception as exc:
        print('MONITOR=FAIL '+type(exc).__name__,file=sys.stderr,flush=True);return 1


if __name__=='__main__':sys.exit(main())
