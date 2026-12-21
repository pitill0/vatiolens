#!/usr/bin/env python3
"""Consistent logical backup + private manifest; no database mutations or expiry."""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess as sp
import tempfile
import time

TABLES = ('grid_telemetry', 'inverter_telemetry')
VIEWS = ('grid_1m', 'grid_15m', 'grid_daily', 'inverter_1m', 'inverter_15m')
ROLES = ('vatiolens_writer','vatiolens_reader','vatiolens_api_owner','vatiolens_api_reader','vatiolens_api_authenticator','vatiolens_grafana','vatiolens_monitor')


def need(ok, msg):
    if not ok: raise RuntimeError(msg)


def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()


def private_dir(path):
    path = Path(path).absolute()
    need(not path.is_symlink() and path.resolve() == path, 'backup directory must not traverse symlinks')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = path.stat()
    need(path.is_dir() and st.st_uid == os.getuid() and st.st_mode & 0o077 == 0, 'backup directory must be owned and private (0700)')
    return path


class DB:
    def __init__(self, container, log, sudo=False):
        need(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',container), 'invalid container name')
        self.d = (['sudo','-n'] if sudo else []) + ['docker']
        self.container, self.log = container, Path(log)
    def run(self, args, data=None, infile=None, outfile=None, timeout=300):
        with self.log.open('ab') as log:
            p = sp.run(self.d+list(args), input=data, stdin=infile, stdout=outfile if outfile is not None else sp.PIPE, stderr=log, timeout=timeout)
        need(p.returncode == 0, f'Docker {args[0]} rc={p.returncode}; private log: {self.log}')
        return p.stdout
    def exec(self, *args, **kw): return self.run(['exec','-i',self.container,*args], **kw)
    def psql_args(self): return ['exec','-i',self.container,'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d','vatiolens','-f','-']
    def sql(self, text, timeout=240): return self.run(self.psql_args(),data=text.encode(),timeout=timeout).decode().strip()
    def identity(self):
        result = json.loads(self.run(['inspect',self.container]))
        need(len(result)==1 and result[0]['State']['Running'], 'database container not running')
        return result[0]


def snapshot_prefix(token=None):
    if token is not None: need(re.fullmatch(r'[0-9A-Fa-f]+-[0-9A-Fa-f]+-\d+',token), 'invalid exported snapshot')
    return ('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n'+
            (f"SET TRANSACTION SNAPSHOT '{token}';\n" if token else '')+
            "SET LOCAL timezone='UTC'; SET LOCAL statement_timeout='180s'; SET LOCAL lock_timeout='3s'; SET LOCAL work_mem='8MB'; SET LOCAL max_parallel_workers_per_gather=0;\n")


def fingerprints(db, token=None):
    pre = snapshot_prefix(token)
    meta = json.loads(db.sql(pre+"""SELECT json_build_object('database',current_database(), 'pg_version',current_setting('server_version_num'), 'timescale',(SELECT extversion FROM pg_extension WHERE extname='timescaledb'), 'edition',current_setting('timescaledb.license'), 'schema',(SELECT array_agg(version ORDER BY version) FROM telemetry.schema_migrations), 'views',(SELECT coalesce(json_agg(view_name ORDER BY view_name),'[]'::json) FROM timescaledb_information.continuous_aggregates WHERE view_schema='analytics'), 'oss_views',(SELECT coalesce(json_agg(c.relname ORDER BY c.relname),'[]'::json) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='analytics_oss' AND c.relkind='r')); ROLLBACK;"""))
    need(meta['database']=='vatiolens' and re.fullmatch(r'17\d{4}',meta['pg_version']) and meta['schema']==[1,2,3] and meta['timescale']=='2.32.2' and meta['edition'] in ('apache','timescale'), 'unsupported database/schema/edition')
    need(set(meta['views']) in (set(),set(VIEWS)), 'unexpected aggregate set')
    oss_views=meta.get('oss_views',[])
    need(set(oss_views) in (set(),set(VIEWS)|{'sealed_days'}), 'unexpected OSS aggregate set')
    groups={}
    for table in TABLES:
        q=f"""SELECT json_build_object('day',day,'rows',count(*),'sha256',encode(sha256(convert_to(string_agg(h,'' ORDER BY observed_at,source_id,message_id),'UTF8')),'hex')) FROM (SELECT date_trunc('day',observed_at) AS day, observed_at,source_id,message_id,encode(sha256(convert_to(to_jsonb(t)::text,'UTF8')),'hex') AS h FROM telemetry.{table} t) s GROUP BY day ORDER BY day;"""
        groups[table]=[json.loads(line) for line in db.sql(pre+q+' ROLLBACK;').splitlines()]
    for view in meta['views']:
        q=f"""SELECT json_build_object('day',day,'rows',count(*),'sha256',encode(sha256(convert_to(string_agg(h,'' ORDER BY h),'UTF8')),'hex')) FROM (SELECT date_trunc('day',bucket) AS day,encode(sha256(convert_to(to_jsonb(t)::text,'UTF8')),'hex') AS h FROM analytics.{view} t) s GROUP BY day ORDER BY day;"""
        groups[view]=[json.loads(line) for line in db.sql(pre+q+' ROLLBACK;').splitlines()]
    for view in oss_views:
        day_expr="day::timestamp AT TIME ZONE 'UTC'" if view=='sealed_days' else "date_trunc('day',bucket)"
        q=f"SELECT json_build_object('day',day,'rows',count(*),'sha256',encode(sha256(convert_to(string_agg(h,'' ORDER BY h),'UTF8')),'hex')) FROM (SELECT {day_expr} AS day,encode(sha256(convert_to(to_jsonb(t)::text,'UTF8')),'hex') AS h FROM analytics_oss.{view} t) s GROUP BY day ORDER BY day;"
        groups['oss_'+view]=[json.loads(line) for line in db.sql(pre+q+' ROLLBACK;').splitlines()]
    return meta,groups


def totals(groups): return {k:sum(day['rows'] for day in v) for k,v in groups.items()}


def sync_file(path):
    with path.open('rb') as f: os.fsync(f.fileno())


def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)


def verify(bundle):
    bundle=Path(bundle)
    need(bundle.is_dir() and not bundle.is_symlink(), 'invalid backup bundle')
    for name in ('manifest.json','database.dump'):
        p=bundle/name
        need(p.is_file() and not p.is_symlink() and p.stat().st_mode & 0o077 == 0,'missing or nonprivate backup file')
    m=json.loads((bundle/'manifest.json').read_text())
    p=bundle/'database.dump'
    need(m['format']==1 and p.stat().st_size==m['bytes'] and sha(p)==m['sha256'],'backup checksum mismatch')
    return m


def create(db, output):
    output=private_dir(output)
    lockfd=os.open(output/'.backup.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(lockfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        info=db.identity(); image=info['Image']
        need(re.fullmatch(r'sha256:[a-f0-9]{64}',image),'unexpected image identity')
        work=Path(tempfile.mkdtemp(prefix='.incomplete-',dir=output))
        start=time.monotonic()
        try:
            with db.log.open('ab') as log:
                holder=sp.Popen(db.d+db.psql_args(),stdin=sp.PIPE,stdout=sp.PIPE,stderr=log,bufsize=0)
                try:
                    holder.stdin.write(b"BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL idle_in_transaction_session_timeout='20min'; SELECT pg_export_snapshot();\n")
                    need(bool(select.select([holder.stdout],[],[],30)[0]),'snapshot export timed out')
                    token=holder.stdout.readline(128).decode().strip()
                    need(re.fullmatch(r'[0-9A-Fa-f]+-[0-9A-Fa-f]+-\d+',token),'snapshot export failed')
                    meta, groups=fingerprints(db,token)
                    dump=work/'database.dump'
                    with dump.open('xb') as f:
                        db.exec('pg_dump','-U','postgres','-d','vatiolens','-Fc','--lock-wait-timeout=5s','--snapshot='+token,outfile=f,timeout=600)
                    need(holder.poll() is None,'snapshot session ended prematurely')
                    holder.stdin.write(b'ROLLBACK;\n\\q\n'); holder.stdin.close()
                    need(holder.wait(timeout=15)==0,'snapshot session did not finish cleanly')
                finally:
                    if holder.poll() is None:
                        holder.terminate()
                        try: holder.wait(timeout=10)
                        except sp.TimeoutExpired: holder.kill();holder.wait()
                    holder.stdin.close();holder.stdout.close()
            with dump.open('rb') as f: toc=db.exec('pg_restore','-l',infile=f,timeout=120)
            need(dump.stat().st_size>0 and all(t.encode() in toc for t in TABLES),'backup TOC missing telemetry')
            after=db.identity()
            need((after['Id'],after['Image'],after['State']['StartedAt'],after['RestartCount'])==(info['Id'],image,info['State']['StartedAt'],info['RestartCount']),'source container changed during backup')
            m={'format':1,'created_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'image_id':image,'image_ref':info['Config']['Image'],'database':meta,'fingerprints':groups,'bytes':dump.stat().st_size,'sha256':sha(dump)}
            (work/'manifest.json').write_text(json.dumps(m,indent=2,sort_keys=True)+'\n')
            verify(work)
            for f in (dump,work/'manifest.json'):sync_file(f)
            sync_dir(work)
            final=output/('vatiolens-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+work.name.split('-')[-1])
            need(not final.exists(),'backup name collision'); work.rename(final);sync_dir(output)
            print(f'BACKUP_BUNDLE=PASS path={final} bytes={m["bytes"]} sha256={m["sha256"]} elapsed_s={time.monotonic()-start:.2f} rows={json.dumps(totals(groups),sort_keys=True)}',flush=True)
            return final,m
        finally:
            if work.exists():shutil.rmtree(work)
    finally:os.close(lockfd)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--container');p.add_argument('--output',type=Path);p.add_argument('--sudo',action='store_true');p.add_argument('--verify-bundle',type=Path);a=p.parse_args()
    if a.verify_bundle is not None and (a.container or a.output or a.sudo):p.error('--verify-bundle is a standalone operation')
    if a.verify_bundle is None and (not a.container or not a.output):p.error('--container and --output are required for backup')
    try:
        if a.verify_bundle is not None:
            m=verify(a.verify_bundle); print(f'BACKUP_VERIFY=PASS bytes={m["bytes"]} sha256={m["sha256"]}',flush=True)
        else:
            out=private_dir(a.output);create(DB(a.container,out/'backup-private.log',a.sudo),out)
    except (RuntimeError,OSError,ValueError,KeyError,sp.TimeoutExpired) as e:
        print('BACKUP=FAIL '+type(e).__name__+(' '+str(e) if isinstance(e,RuntimeError) else ''),flush=True);raise SystemExit(1)

if __name__=='__main__':main()
