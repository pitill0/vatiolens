#!/usr/bin/env python3
"""Root-owned systemd operational integration for the dedicated reference database."""
import argparse
import datetime as dt
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess as sp
import sys
import tempfile
import urllib.parse as url

sys.path.insert(0,str(Path(__file__).resolve().parent))
import backup as b
import monitor as m
import health as h
import alerts as alerts
import monitor_identity as identity

STATE = Path('/var/lib/vatiolens-ops')
UNIT_DIR = Path('/etc/systemd/system')
TEST_UNIT_DIR = Path('/run/systemd/system')
FILES = ('backup.py','archive.py','monitor.py','monitor_identity.py','monitor_role.sql',
         'monitor_oss_grants.sql','oss_rollups.py','operations.py','health.py','alerts.py')
UTC = dt.timezone.utc


def require_root():
    b.need(os.getuid()==0 and os.geteuid()==0,'root required')


def utc_now(): return dt.datetime.now(UTC)


def layout(state, container, project=None):
    state=Path(state)
    if project is None:
        b.need(state==STATE and container=='svc-timescaledb','reference layout required')
        return 'vatiolens-ops',UNIT_DIR,('svc-vatiolens-ingestor','svc-postgrest')
    b.need(re.fullmatch(r'vatiolens-test-038d1b1-[a-z0-9]+',project) is not None,'invalid disposable project')
    b.need(state==Path('/var/lib')/project and container==project+'-timescaledb-1','disposable layout required')
    return project,TEST_UNIT_DIR,()


def safe_root(path):
    p=Path(path);b.need(p.is_absolute() and p.resolve()==p,'unsafe state path')
    for parent in (p,*p.parents):
        if parent.exists():
            s=parent.stat();b.need(parent.is_dir() and s.st_uid==0 and not s.st_mode&0o022,'untrusted state ancestry')
    return b.private_dir(p)


def write_atomic(path, data, mode=0o600):
    path=Path(path);fd,name=tempfile.mkstemp(prefix='.tmp-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),mode);f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path);b.sync_dir(path.parent)
    finally:
        if os.path.exists(name):os.unlink(name)


def json_write(path, data):
    write_atomic(path,(json.dumps(data,sort_keys=True,allow_nan=False)+'\n').encode())


def status_healthy(path, now=None):
    try:
        value=json.loads(identity.private_text(path))
        stamp=dt.datetime.fromisoformat(value['at']);age=((now or utc_now())-stamp).total_seconds()
        return value['ok'] is True and 0<=age<=2*3600
    except (OSError,ValueError,TypeError,KeyError,RuntimeError):return False


def kuma_url(value, allow_http=False):
    u=url.urlsplit(value)
    b.need(u.scheme in (('https','http') if allow_http else ('https',)) and u.hostname and not u.username and not u.password and not u.fragment and not u.query and re.fullmatch(r'/api/push/[A-Za-z0-9_-]+',u.path),'invalid Kuma push URL')
    b.need(not any(c.isspace() for c in value),'invalid whitespace')
    _=u.port  # validate range and format
    return value


def unit_text(state, container, prefix, mode, project=None):
    b.need(mode in ('check','backup'),'unknown service')
    layout(state,container,project)
    state=Path(state);args=f' --project {project}' if project else ''
    return f'''[Unit]
Description=VatioLens {mode} ({prefix})
After=docker.service

[Service]
Type=oneshot
User=root
Group=root
UMask=0077
Environment=PATH=/usr/bin:/bin
ExecStart=/usr/bin/python3 -I -B {state}/code/operations.py run {mode} --state {state} --container {container}{args}
TimeoutStartSec={'90s' if mode=='check' else '30min'}
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
ReadWritePaths={state}
'''


def timer_text(prefix, mode, test=False):
    b.need(mode in ('check','backup'),'unknown timer')
    delay='3s' if test else ('1min' if mode=='check' else '5min')
    repeat='1h' if test or mode=='backup' else '1min'
    return f'''[Unit]
Description=VatioLens {mode} timer ({prefix})

[Timer]
OnActiveSec={delay}
OnUnitInactiveSec={repeat}
AccuracySec=1s
Unit={prefix}-{mode}.service

[Install]
WantedBy=timers.target
'''


def ctl(*args):
    p=sp.run(['systemctl',*args],stdout=sp.PIPE,stderr=sp.PIPE,timeout=1900)
    b.need(p.returncode==0,'systemctl '+args[0]+' failed')
    return p.stdout.decode().strip()


def check_reference(db):
    b.need(db.container=='svc-timescaledb','reference database name mismatch')
    info=db.identity();b.need(not info['HostConfig'].get('PortBindings'),'reference SQL unexpectedly published')
    meta=m.query(db,"SELECT json_build_object('database',current_database(),'edition',current_setting('timescaledb.license'),'schema',(SELECT array_agg(version ORDER BY version) FROM telemetry.schema_migrations),'monitor',EXISTS(SELECT FROM pg_roles WHERE rolname='vatiolens_monitor'))")
    b.need(meta=={'database':'vatiolens','edition':'apache','schema':[1,2,3],'monitor':False},'unexpected reference schema or existing role; stop and inspect')
    for table,(source,limit,_) in m.SOURCES.items():
        b.need(m.fresh(m.query(db,m.telemetry_sql(table,source))['age_s'],limit),'reference source stale')


def install(state,container,project=None):
    require_root();state=Path(state);prefix,units,_=layout(state,container,project)
    # First-time installation only. Never replace a live unit, secret or state.
    b.need(not state.exists() and not state.is_symlink(),'existing state: manual inspection required')
    names=[f'{prefix}-{mode}.{kind}' for mode in ('backup','check') for kind in ('service','timer')]
    for name in names:
        for directory in (UNIT_DIR,TEST_UNIT_DIR,Path('/usr/lib/systemd/system'),Path('/lib/systemd/system')):
            b.need(not (directory/name).exists() and not (directory/name).is_symlink(),'unit already exists')
    root=safe_root(state);code=b.private_dir(root/'code');b.private_dir(root/'backups');b.private_dir(root/'logs')
    b.need(shutil.disk_usage(root).free>=8*1024**3,'insufficient free disk for operational installation')
    db=b.DB(container,root/'logs'/'install-private.log')
    if project:
        i=db.identity();b.need(i['Config']['Labels']['com.docker.compose.project']==project,'disposable database ownership mismatch')
    else:check_reference(db)
    # The operator explicitly trusts this exact checkout; all runtime files are
    # subsequently copied into a root-owned, non-user-writable private tree.
    for name in FILES:
        src=Path(__file__).resolve().parent/name
        b.need(src.is_file() and not src.is_symlink(),'missing runtime file')
        write_atomic(code/name,src.read_bytes())
    key=root/'monitor.secret';write_atomic(key,(secrets.token_hex(32)+'\n').encode())
    identity.install(db,key)
    r=identity.MonitorDB(container,root/'logs'/'install-private.log',key)
    b.need(r.sql('SELECT current_user;')=='vatiolens_monitor','restricted login failed')
    # Install but do not enable timers before the initial backup and check pass.
    for mode in ('backup','check'):
        write_atomic(units/f'{prefix}-{mode}.service',unit_text(root,container,prefix,mode,project).encode(),0o644)
        write_atomic(units/f'{prefix}-{mode}.timer',timer_text(prefix,mode,project is not None).encode(),0o644)
    ctl('daemon-reload');print('OPS_INSTALL=PASS timers=disabled',flush=True)


def run(state,container,mode,project=None):
    require_root();prefix,_,services=layout(state,container,project);root=safe_root(state)
    logs=safe_root(root/'logs');backup=safe_root(root/'backups')
    if mode=='backup':
        ok=False
        try:
            m.backup_tick(b.DB(container,logs/'backup-private.log'),backup,24,8*1024**3)
            ok=True;return 0
        finally:json_write(root/'backup-status.json',{'ok':ok,'at':utc_now().isoformat()})
    report={'healthy':False,'checks':{'monitor':'FAIL'},'metrics':{}}
    try:
        db=identity.MonitorDB(container,logs/'monitor-private.log',root/'monitor.secret')
        report=m.collect(db,backup,min_free=8*1024**3,services=services)
        report['checks']['backup_scheduler']='PASS' if status_healthy(root/'backup-status.json') else 'FAIL'
        report['healthy']=not any(v=='FAIL' for v in report['checks'].values())
    except Exception as exc:
        report['metrics']['monitor_error']=type(exc).__name__
        report['checks']['monitor']='FAIL'
        report['healthy']=False
    unknown={key for key,value in report.get('health',{}).get('checks',{}).items() if value=='UNKNOWN'}
    if 'monitor_error' in report['metrics']:
        unknown.add('backup_scheduler')
    report['health']=h.evaluate(report['checks'],unknown=unknown,services=services,supervised=True)
    report['at']=utc_now().isoformat()
    json_write(root/'last-check.json',report)
    print(json.dumps(report,sort_keys=True,allow_nan=False),flush=True)
    path=root/'kuma.url'
    if alerts.present(root/'kuma-scoped'):
        alerts.deliver(root,report,services,m.push,identity.private_text,json_write)
    elif path.exists() or path.is_symlink():
        allow_http=(root/'kuma.allow-http').exists()
        m.push(path,report['healthy'],allow_http=allow_http)
    return 0 if report['healthy'] else 1


def configure_kuma(allow_http):
    require_root();root=safe_root(STATE);p=root/'kuma.url'
    b.need((root/'code'/'operations.py').is_file() and not p.exists() and not p.is_symlink(),'install first; existing token must be rotated explicitly')
    b.need(sys.stdin.isatty() and sys.stderr.isatty(),'interactive terminal required')
    value=kuma_url(getpass.getpass('Kuma push URL (input hidden): '),allow_http)
    if allow_http:write_atomic(root/'kuma.allow-http',b'explicit operator opt-in\n')
    write_atomic(p,(value+'\n').encode());print('KUMA_CONFIGURED=PASS (no notification sent)')


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    for cmd in ('install','run'):
        s=sub.add_parser(cmd)
        if cmd=='run':s.add_argument('mode',choices=('check','backup'))
        s.add_argument('--state',type=Path,default=STATE);s.add_argument('--container',default='svc-timescaledb');s.add_argument('--project')
    s=sub.add_parser('configure-kuma');s.add_argument('--allow-http',action='store_true')
    s=sub.add_parser('test-kuma');s.add_argument('status',choices=('up','down'))
    s=sub.add_parser('configure-kuma-scoped');s.add_argument('--allow-http',action='store_true')
    sub.add_parser('cutover-kuma-scoped')
    a=p.parse_args()
    try:
        if a.command=='install':install(a.state,a.container,a.project);return 0
        if a.command=='run':return run(a.state,a.container,a.mode,a.project)
        if a.command=='configure-kuma':configure_kuma(a.allow_http);return 0
        require_root();root=safe_root(STATE)
        if a.command=='configure-kuma-scoped':
            alerts.configure(root,kuma_url,identity.private_text,write_atomic,json_write,a.allow_http);return 0
        if a.command=='cutover-kuma-scoped':
            alerts.cutover(root,identity.private_text);return 0
        m.push(root/'kuma.url',a.status=='up',allow_http=(root/'kuma.allow-http').exists());print('KUMA_TEST='+a.status.upper()+' PASS');return 0
    except Exception as exc:
        print('OPS=FAIL '+type(exc).__name__,file=sys.stderr,flush=True);return 1

if __name__=='__main__':sys.exit(main())
