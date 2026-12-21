#!/usr/bin/env python3
import os, re, secrets, subprocess as sp, sys
from pathlib import Path
os.umask(0o077)
os.chdir(Path(__file__).resolve().parent)
D=['sudo','docker'] if os.getenv('VATIOLENS_SUDO')=='1' else ['docker']
C=D+['compose','--env-file','.env','-f','compose.yaml','-p',os.getenv('API_PROJECT','vatiolens-postgrest')]
p=Path('.env')
if not p.exists():
    vals=dict(API_DB_PASSWORD=secrets.token_hex(32),API_JWT_SECRET=secrets.token_hex(32),POSTGREST_IMAGE=os.environ['POSTGREST_IMAGE'],SQL_NETWORK=os.environ['SQL_NETWORK'],API_DB_HOST=os.getenv('API_DB_HOST','svc-timescaledb'),POSTGREST_CONTAINER=os.getenv('POSTGREST_CONTAINER','svc-postgrest'))
    if not all(re.fullmatch(r'[A-Za-z0-9_./:@-]+',v) for v in vals.values()):raise SystemExit('invalid configuration')
    with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:f.writelines(f'{k}={v}\n' for k,v in vals.items())
if p.is_symlink() or p.stat().st_mode & 0o777 != 0o600:raise SystemExit('unsafe env')
v=dict(line.split('=',1) for line in p.read_text().splitlines())
if not re.fullmatch('[0-9a-f]{64}',v['API_DB_PASSWORD']):raise SystemExit('invalid password format')
sp.run(C+['config','--quiet'],check=True)
sql="\\set api_password '"+v['API_DB_PASSWORD']+"'\n"+Path('migrations/002.sql').read_text()
with open('migration-private.log','wb') as log:
    sp.run(D+['exec','-i',v['API_DB_HOST'],'psql','-X','-U','postgres','-d','vatiolens','-v','ON_ERROR_STOP=1'],input=sql.encode(),stdout=log,stderr=log,check=True)
print('MIGRATION_002=PASS',flush=True)
sp.run(C+['up','-d'],check=True)
