#!/usr/bin/env python3
"""Read-only full-row archive of one closed Madrid day; no expiry command."""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import backup as b
from oss_rollups import TZ,predicate

PGARGS=('psql','-X','-q','-v','ON_ERROR_STOP=1','-U','postgres','-d','vatiolens')
ENV='PGOPTIONS=-c timezone=UTC -c datestyle=ISO,YMD -c extra_float_digits=3 -c statement_timeout=120000 -c lock_timeout=3000'


def stats(path):
    csv.field_size_limit(16*1024*1024)
    with gzip.open(path,'rt',encoding='utf-8',newline='') as f:
        reader=csv.reader(f,strict=True);header=next(reader)
        b.need(len(header)==len(set(header)) and all(re.fullmatch(r'[a-z_][a-z0-9_]*',x) for x in header),'invalid archive header')
        count=0
        for row in reader:
            b.need(len(row)==len(header),'archive column mismatch');count+=1
    with gzip.open(path,'rb') as f:raw_sha=hashlib.file_digest(f,'sha256').hexdigest()
    return {'columns':header,'rows':count,'raw_sha256':raw_sha,'sha256':b.sha(path),'bytes':path.stat().st_size}


def verify(bundle):
    bundle=Path(bundle);b.need(bundle.is_dir() and not bundle.is_symlink() and bundle.stat().st_mode & 0o077 == 0,'archive must be private')
    for name in ('manifest.json','rows.csv.gz'):
        p=bundle/name;b.need(p.is_file() and not p.is_symlink() and p.stat().st_mode & 0o077 == 0,'archive file must be private')
    m=json.loads((bundle/'manifest.json').read_text())
    b.need(m['format']==1 and m['table'] in b.TABLES and dt.date.fromisoformat(m['day']).isoformat()==m['day'] and m['schema']==[1,2,3] and m['timezone']=='Europe/Madrid','archive metadata mismatch')
    b.need(m['data']==stats(bundle/'rows.csv.gz'),'archive checksum or row count mismatch')
    return m


def create(db,out,table,day):
    b.need(table in b.TABLES and day<dt.datetime.now(TZ).date(),'closed day and known table required')
    b.need(db.sql("BEGIN READ ONLY; SELECT (current_database()='vatiolens' AND (SELECT array_agg(version ORDER BY version) FROM telemetry.schema_migrations)=ARRAY[1,2,3])::text; ROLLBACK;")=='true','unsupported schema')
    out=b.private_dir(out);work=Path(tempfile.mkdtemp(prefix='.incomplete-',dir=out))
    try:
        raw=work/'rows.csv';z=work/'rows.csv.gz'
        # COPY is one MVCC statement; deterministic ordering and session output settings.
        sql=f'COPY (SELECT * FROM telemetry.{table} WHERE {predicate(day)} ORDER BY observed_at,source_id,message_id) TO STDOUT WITH (FORMAT CSV, HEADER true);'
        with raw.open('xb') as f:
            db.run(['exec','-i','-e',ENV,db.container,*PGARGS,'-c',sql],outfile=f,timeout=240)
        with raw.open('rb') as f,z.open('xb') as dest,gzip.GzipFile(filename='',fileobj=dest,mode='wb',mtime=0) as g:shutil.copyfileobj(f,g)
        raw.unlink()
        m={'format':1,'schema':[1,2,3],'table':table,'day':day.isoformat(),'timezone':'Europe/Madrid','data':stats(z)}
        (work/'manifest.json').write_text(json.dumps(m,indent=2,sort_keys=True)+'\n');verify(work)
        for p in (z,work/'manifest.json'):b.sync_file(p)
        b.sync_dir(work);final=out/(table+'-'+day.isoformat()+'-'+work.name.split('-')[-1]);b.need(not final.exists(),'archive name collision');work.rename(final);b.sync_dir(out)
        print(f'ARCHIVE_BUNDLE=PASS table={table} day={day} rows={m["data"]["rows"]} bytes={m["data"]["bytes"]}',flush=True)
        return final,m
    finally:
        if work.exists():shutil.rmtree(work)


def main():
    os.umask(0o077);p=argparse.ArgumentParser(description=__doc__);p.add_argument('--container');p.add_argument('--output',type=Path);p.add_argument('--table',choices=b.TABLES);p.add_argument('--day',type=dt.date.fromisoformat);p.add_argument('--sudo',action='store_true');p.add_argument('--verify',type=Path);a=p.parse_args()
    if a.verify:
        b.need(not any((a.container,a.output,a.table,a.day,a.sudo)),'verify is standalone');verify(a.verify);print('ARCHIVE_VERIFY=PASS');return
    b.need(all((a.container,a.output,a.table,a.day)),'container, output, table and day required');out=b.private_dir(a.output);create(b.DB(a.container,out/'archive-private.log',a.sudo),out,a.table,a.day)

if __name__=='__main__':
    try:main()
    except (RuntimeError,ValueError,OSError,KeyError,csv.Error) as exc:print('ARCHIVE=FAIL '+type(exc).__name__,file=sys.stderr);sys.exit(1)
