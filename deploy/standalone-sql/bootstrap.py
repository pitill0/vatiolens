#!/usr/bin/env python3
"""Provision a dedicated SQL-only Compose project, never a shared database."""
import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import subprocess as sp
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT/'deploy/standalone'))
from mqtt_probe import MQTT
SECRET_KEYS = ('TIMESCALE_ADMIN_PASSWORD', 'TIMESCALE_WRITER_PASSWORD', 'API_DB_PASSWORD',
               'API_JWT_SECRET', 'GRAFANA_PASSWORD', 'GRAFANA_DB_PASSWORD',
               'MQTT_GRID_PASSWORD', 'MQTT_INVERTER_PASSWORD', 'MQTT_INGESTOR_PASSWORD')
PORTS = {'MQTT_PORT': '11883', 'API_PORT': '13001', 'GRAFANA_PORT': '13000'}
BROKER = 'eclipse-mosquitto@sha256:a908c65cc8e67ec9d292ef27c2c0360dbaaee7eb1b935cdd194e67697f15dea1'


def need(ok, message):
    if not ok:
        raise RuntimeError(message)


def read_env(path):
    need(not path.is_symlink() and path.is_file() and stat.S_IMODE(path.stat().st_mode) == 0o600,
         '.env must be a regular 0600 file')
    result = {}
    for line in path.read_text().splitlines():
        key, sep, value = line.partition('=')
        need(sep and key not in result, 'invalid/duplicate env key')
        result[key] = value
    need(set(result) == set(SECRET_KEYS) | set(PORTS), 'unexpected/missing env keys')
    need(all(re.fullmatch('[0-9a-f]{64}', result[k]) for k in SECRET_KEYS), 'invalid secret format')
    need(all(re.fullmatch('[0-9]{1,5}', result[k]) and 0 <= int(result[k]) <= 65535 for k in PORTS), 'invalid port')
    used = [int(result[k]) for k in PORTS if int(result[k])]
    need(len(used) == len(set(used)), 'duplicate nonzero ports')
    return result


def token(values, **claims):
    def enc(raw): return base64.urlsafe_b64encode(raw).rstrip(b'=')
    payload = dict(role='vatiolens_api_reader', aud='vatiolens-api', exp=int(time.time()) + 600)
    payload.update(claims)
    body = enc(b'{"alg":"HS256","typ":"JWT"}') + b'.' + enc(json.dumps(payload).encode())
    return (body + b'.' + enc(hmac.new(values['API_JWT_SECRET'].encode(), body, hashlib.sha256).digest())).decode()


def failure_kind(raw):
    # Only emit fixed categories, never daemon output or arguments with secrets.
    raw = raw.lower()
    for label, markers in (
        ('port-not-found', (b'no port', b'port is not published', b'port not found', b'not mapped')),
        ('service-not-running', (b'is not running', b'no container', b'no such container')),
        ('address-in-use', (b'address already in use', b'port is already allocated')),
        ('permission-denied', (b'permission denied', b'operation not permitted', b'unable to open config file', b'unable to open acl file', b'unable to open password file', b'unable to open pwfile')),
        ('unhealthy', (b'unhealthy', b'health check failed', b'not healthy', b'healthcheck')),
        ('sql-error', (b'error:', b'fatal:')),
    ):
        if any(marker in raw for marker in markers):
            return label
    return 'unclassified'


def published_port(info, port):
    need(info.get('State', {}).get('Running') is True, 'published-port service not running')
    bindings = (info.get('NetworkSettings', {}).get('Ports') or {}).get(f'{port}/tcp')
    need(isinstance(bindings, list) and len(bindings) == 1, 'expected exactly one published TCP binding')
    binding = bindings[0]
    need(binding.get('HostIp') == '127.0.0.1', 'published port is not loopback-only')
    value = binding.get('HostPort', '')
    need(isinstance(value, str) and re.fullmatch(r'[0-9]{1,5}', value) and 1 <= int(value) <= 65535,
         'invalid allocated host port')
    return int(value)


# Only public, versioned bind-mounted configuration. Never include .env or hashes.
PUBLIC_BINDS = ('mosquitto.conf', 'mosquitto.acl', 'grafana/dashboard.yaml',
                'grafana/datasource.yaml', '../grafana-sql/energy.json', '../grafana-sql/grid.json')


def normalize_bind_assets(here):
    paths = [(here / rel).absolute() for rel in PUBLIC_BINDS]
    for path in paths:
        canonical = Path(os.path.abspath(path))
        need(path.resolve() == canonical and not path.is_symlink() and path.is_file(),
             'unsafe or missing public bind asset')
    for path in paths:
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o444 != 0o444:
            path.chmod(mode | 0o444)
        need(stat.S_IMODE(path.stat().st_mode) & 0o444 == 0o444,
             'public bind asset must be readable by the container UID')


class Stack:
    def __init__(self, project, here=HERE, demo=False):
        need(re.fullmatch(r'vatiolens-[a-z0-9][a-z0-9-]{0,40}', project), 'project must start with vatiolens-')
        need(project.startswith('vatiolens-demo-') == demo, 'demo project prefix requires explicit demo mode')
        self.project, self.here, self.demo = project, here.resolve(), demo
        self.d = ['sudo', 'docker'] if os.getenv('VATIOLENS_SUDO') == '1' else ['docker']
        self.c = self.d + ['compose', '--env-file', str(self.here/'.env'), '-f', str(self.here/('.demo-compose.yaml' if demo else 'compose.yaml')), '-p', project]
        # Compose shell variables override env-file values; suppress such overrides.
        self.env = {k:v for k,v in os.environ.items() if k not in SECRET_KEYS and k not in PORTS and not k.startswith('COMPOSE_')}
        self.log = self.here/'.bootstrap-private.log'
        need(not self.log.is_symlink(), 'unsafe private log')

    def run(self, cmd, data=None, timeout=600):
        # Compose arguments may include paths or credentials; emit only allowlisted verbs.
        action = 'external'
        if cmd[:len(self.c)] == self.c:
            args = cmd[len(self.c):]
            if args[:2] == ['--profile', 'observability']:
                args = args[2:]
            verb = args[0] if args else ''
            action = 'compose.' + (verb if verb in {'config','up','exec','logs','down','port'} else 'other')
        elif cmd[:len(self.d)] == self.d:
            verb = cmd[len(self.d)]
            action = 'docker.' + (verb if verb in {'ps','inspect','run','volume','network'} else 'other')
        try:
            p = sp.run(cmd, input=data, capture_output=True, timeout=timeout, cwd=self.here, env=self.env)
        except sp.TimeoutExpired:
            raise RuntimeError(f'{action} timeout; private log: {self.log}') from None
        if p.returncode:
            self.private_log(p.stdout + b'\n' + p.stderr + b'\n')
            raise RuntimeError(f'{action} rc={p.returncode} category={failure_kind(p.stderr)}; private log: {self.log}')
        return p.stdout

    def private_log(self, raw):
        fd = os.open(self.log, os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'ab') as log:
            os.fchmod(log.fileno(), 0o600)
            log.write(raw + b'\n')

    def failure_snapshot(self):
        # Capture before cleanup. Never emit raw Docker output, health text or env.
        self.own()
        for cid in self.ids():
            info = json.loads(self.run(self.d+['inspect',cid]))[0]
            service = info['Config']['Labels']['com.docker.compose.service']
            state = info['State']
            health = state.get('Health') or {}
            allowed = {'created','running','restarting','exited','paused','dead','removing','healthy','unhealthy','starting'}
            status = state.get('Status')
            health_status = health.get('Status')
            proc = sp.run(self.d+['logs','--tail','100',cid], capture_output=True,
                          timeout=20, cwd=self.here, env=self.env)
            raw = proc.stdout + b'\n' + proc.stderr
            health_raw = json.dumps(health.get('Log', [])).encode()
            self.private_log(b'CONTAINER '+service.encode()+b'\n'+raw+b'\n'+health_raw)
            print(f'FAILURE_CONTAINER service={service} state={status if status in allowed else "unknown"} '
                  f'health={health_status if health_status in allowed else "none"} '
                  f'exit={int(state.get("ExitCode", -1))} restarts={int(info.get("RestartCount", 0))} '
                  f'category={failure_kind(raw+health_raw)}', flush=True)

    def compose(self, *args, data=None, timeout=600):
        return self.run(self.c+list(args), data, timeout)

    def ids(self):
        return self.run(self.d+['ps','-aq','--filter','label=com.docker.compose.project='+self.project]).decode().split()

    def own(self):
        for cid in self.ids():
            info = json.loads(self.run(self.d+['inspect',cid]))[0]
            labels = info['Config']['Labels']
            need(labels.get('com.docker.compose.project.working_dir') == str(self.here), 'project belongs to another workspace')
            need(labels.get('com.docker.compose.service') in {'mosquitto','timescaledb','ingestor','postgrest','grafana'}, 'unexpected service in project')

    def prepare(self):
        self.own()
        path = self.here/'.env'
        marker = self.here/'.project'
        need(not marker.is_symlink() and (not marker.exists() or marker.read_text().strip()==self.project), 'workspace project mismatch')
        if self.demo:
            from demo_assets import prepare
            need(marker.exists() or (not path.exists() and not self.ids() and not self.run(self.d+['volume','ls','-q','--filter','label=com.docker.compose.project='+self.project]).strip()), 'demo requires fresh workspace or matching marker')
            prepare(self.here)
        normalize_bind_assets(self.here)
        print('PUBLIC_BIND_ASSETS=PASS', flush=True)
        auth = self.here/'.mqtt-auth'
        if not path.exists():
            need(not path.is_symlink(), 'unsafe env')
            volumes = self.run(self.d+['volume','ls','-q','--filter','label=com.docker.compose.project='+self.project])
            need(not self.ids() and not volumes.strip() and not auth.exists(), 'existing state without credentials; restore .env')
            vals = {k:secrets.token_hex(32) for k in SECRET_KEYS}
            vals.update({k:os.getenv(k,v) for k,v in PORTS.items()})
            fd = os.open(path, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
            with os.fdopen(fd,'w') as f: f.writelines(f'{k}={v}\n' for k,v in vals.items())
        self.values = read_env(path)
        if not marker.exists():
            need(not self.ids() and not self.run(self.d+['volume','ls','-q','--filter','label=com.docker.compose.project='+self.project]).strip(), 'existing project without workspace marker')
            with marker.open('x') as f: f.write(self.project+'\n')
        need(not auth.is_symlink(), 'unsafe auth directory')
        auth.mkdir(mode=0o700, exist_ok=True)
        passwd = auth/'passwords'
        if not passwd.exists():
            # Do not silently rotate credentials of an existing broker.
            need(not self.ids(), 'existing project without MQTT hashes; restore matching file')
            lines = ''.join(f'vatiolens-{r.lower()}\n{self.values["MQTT_"+r+"_PASSWORD"]}\n' for r in ('GRID','INVERTER','INGESTOR'))
            script = '''umask 077
f=/auth/passwords.new
rm -f "$f"
first=1
while IFS= read -r user && IFS= read -r password; do
 if [ "$first" = 1 ]; then mosquitto_passwd -b -c "$f" "$user" "$password"; first=0
 else mosquitto_passwd -b "$f" "$user" "$password"; fi
done
test "$first" = 0
chown 1883:1883 "$f"
chmod 640 "$f"
mv "$f" /auth/passwords
'''
            self.run(self.d+['run','--rm','-i','--network','none','--user','0:0','--entrypoint','sh','-v',f'{auth}:/auth',BROKER,'-ec',script],lines.encode())
        need(not passwd.is_symlink() and passwd.is_file(), 'unsafe password file')
        self.compose('config','--quiet')

    def probe_broker_files(self):
        # Verify access with the actual image and UID, not host root.
        paths = ((self.here/'mosquitto.conf', '/mosquitto/config/mosquitto.conf'),
                 (self.here/('.demo/mosquitto.acl' if self.demo else 'mosquitto.acl'), '/mosquitto/config/vatiolens.acl'),
                 (self.here/'.mqtt-auth/passwords', '/mosquitto/config/vatiolens.passwd'))
        args = self.d+['run','--rm','--network','none','--user','1883:1883','--entrypoint','sh']
        for src, dst in paths:
            args += ['-v', f'{src}:{dst}:ro']
        script = ' && '.join(f'test -r {dst} && test -s {dst}' for _, dst in paths)
        try:
            self.run(args+[BROKER,'-ec',script], timeout=60)
        except RuntimeError as e:
            raise RuntimeError('MQTT_BIND_READABILITY=FAIL; '+str(e)) from None
        print('MQTT_BIND_READABILITY=PASS uid=1883', flush=True)

    def wait_broker(self, seconds=60):
        deadline = time.monotonic()+seconds
        while time.monotonic()<deadline:
            try:
                with MQTT(self.port('mosquitto',1883)) as c:
                    if c.connect('vatiolens-grid', self.values['MQTT_GRID_PASSWORD']) == 0:
                        print('MQTT_BOOTSTRAP_AUTH_READY=PASS', flush=True)
                        return
            except (OSError, EOFError, RuntimeError, ValueError, AssertionError):
                pass
            time.sleep(2)
        raise RuntimeError('MQTT_BOOTSTRAP_AUTH_READY timeout (published loopback port and authenticated CONNACK required)')

    def sql(self, text):
        return self.compose('exec','-T','timescaledb','psql','-X','-qAt','-U','postgres','-d','vatiolens','-v','ON_ERROR_STOP=1','-f','-', data=text.encode(), timeout=120).decode().strip()

    def bootstrap(self, profile):
        self.prepare()
        self.probe_broker_files()
        self.compose('up','-d','--wait','--wait-timeout','180','timescaledb','mosquitto')
        self.wait_broker()
        self.sql((ROOT/'deploy/timescaledb/migrations/001.sql').read_text())
        self.sql("\\set api_password '"+self.values['API_DB_PASSWORD']+"'\n"+(ROOT/'deploy/postgrest/migrations/002.sql').read_text())
        self.sql((ROOT/'deploy/timescaledb/migrations/003.sql').read_text())
        need(self.sql('SELECT string_agg(version::text,\',\' ORDER BY version) FROM telemetry.schema_migrations;')=='1,2,3','unexpected schema version')
        if profile == 'observability':
            # Use canonical grants; the dedicated project has no shared SQL roles.
            role = (ROOT/'deploy/grafana-sql/role.sql').read_text()
            create = next(line for line in role.splitlines() if line.startswith('CREATE ROLE '))
            guarded = "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='vatiolens_grafana') THEN CREATE ROLE vatiolens_grafana LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT; END IF; IF EXISTS (SELECT FROM pg_roles WHERE rolname='vatiolens_grafana' AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls OR rolinherit OR NOT rolcanlogin)) THEN RAISE EXCEPTION 'unexpected Grafana role'; END IF; END $$;\nALTER ROLE vatiolens_grafana PASSWORD :'grafana_password';"
            self.sql("\\set grafana_password '"+self.values['GRAFANA_DB_PASSWORD']+"'\n"+role.replace(create,guarded,1))
        self.compose('up','-d','--build','--wait','--wait-timeout','180','ingestor','postgrest',timeout=1800)
        if profile == 'observability':
            self.compose('--profile','observability','up','-d','--wait','--wait-timeout','180','grafana')
        print(f'SQL_STANDALONE_BOOTSTRAP=PASS profile={profile}',flush=True)

    def port(self, service, port):
        need((service, port) in {('mosquitto',1883),('postgrest',3000),('grafana',3000)}, 'unexpected published service')
        matches = []
        for cid in self.ids():
            info = json.loads(self.run(self.d+['inspect',cid]))[0]
            labels = info['Config']['Labels']
            need(labels.get('com.docker.compose.project') == self.project and
                 labels.get('com.docker.compose.project.working_dir') == str(self.here), 'published-port project ownership mismatch')
            if labels.get('com.docker.compose.service') == service:
                matches.append(info)
        need(len(matches) == 1, f'published-port expected one {service} container')
        return published_port(matches[0], port)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(); p.add_argument('--project',default='vatiolens-sql'); p.add_argument('--profile',choices=['minimal','observability'],default='minimal'); p.add_argument('--token',action='store_true'); a=p.parse_args()
    if a.token:
        print(token(read_env(HERE/'.env'))); return
    Stack(a.project).bootstrap(a.profile)


if __name__ == '__main__':
    try: main()
    except (RuntimeError, ValueError, OSError, sp.TimeoutExpired) as e:
        raise SystemExit('BOOTSTRAP=FAIL '+str(e) if isinstance(e,RuntimeError) else 'BOOTSTRAP=FAIL '+type(e).__name__) from None
