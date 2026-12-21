#!/usr/bin/env python3
"""Isolated integration gate. Never publish to a production MQTT broker."""
import datetime as dt
import hashlib
import json
import os
import subprocess as sp
import sys
import time
from pathlib import Path

D = ['sudo', 'docker'] if os.getenv('VATIOLENS_SUDO') == '1' else ['docker']
P = os.environ['VATIOLENS_PROJECT']
DB = os.environ['VATIOLENS_DB_CONTAINER']
ING = os.environ['VATIOLENS_INGESTOR_CONTAINER']
BROKER = os.environ['VATIOLENS_TEST_BROKER']
if not all(v.startswith('vatiolens-test-') for v in (P, DB, ING, BROKER)):
    raise SystemExit('Refusing to run integration gate outside a test project')
C = D + ['compose', '--env-file', '.env', '-f', 'compose.yaml', '-p', P]
GRID = 'power_mean_w power_min_w power_max_w power_last_w positive_energy_estimate_wh negative_energy_estimate_wh coverage_s coverage_fraction window_start_elapsed_s window_end_elapsed_s sample_count discontinuities quality sign_convention'.split()
INV = 'battery_a battery_charge_daily_kwh battery_discharge_daily_kwh battery_soc_pct battery_temp_c battery_v battery_w grid_bought_daily_kwh grid_hz grid_sold_daily_kwh grid_v grid_w inverter_w load_daily_kwh load_w pv1_w pv2_w pv_daily_kwh'.split()
META = ['quality', 'correlation', 'sign_convention', 'acquisition_mode']
SOURCE = 'sql-probe'


def run(cmd, data=None, check=True, timeout=60):
    p = sp.run(cmd, input=data, text=True, capture_output=True, timeout=timeout)
    if check and p.returncode:
        # Only synthetic SQL commands; no environment/credentials in command or report.
        raise RuntimeError(f'command failed rc={p.returncode}: {cmd[:5]}: {p.stderr[-1000:]}')
    return p


def inspect(name):
    return json.loads(run(D + ['inspect', name]).stdout)[0]


def query(sql, role='postgres', check=True):
    if role == 'writer':
        cmd = D + ['exec', '-i', DB, 'sh', '-c',
                   'PGPASSWORD="$VATIOLENS_WRITER_PASSWORD" exec psql -X -h 127.0.0.1 -U vatiolens_writer -d vatiolens -At -v ON_ERROR_STOP=1']
    else:
        cmd = D + ['exec', '-i', DB, 'psql', '-X', '-U', 'postgres', '-d', 'vatiolens', '-At', '-v', 'ON_ERROR_STOP=1']
    return run(cmd, '\\set VERBOSITY verbose\n' + sql + '\n', check=check)


def scalar(sql):
    return query(sql).stdout.strip()


def rows(kind):
    return [json.loads(x) for x in query(f"SELECT row_to_json(t) FROM telemetry.{kind}_telemetry t WHERE source_id='{SOURCE}' ORDER BY observed_ns").stdout.splitlines() if x]


def wait(label, fn, seconds=100):
    end = time.monotonic() + seconds
    last = None
    while time.monotonic() < end:
        try:
            if fn():
                print(label + '=PASS', flush=True)
                return
        except (RuntimeError, sp.TimeoutExpired, ValueError) as e:
            last = type(e).__name__
        time.sleep(2)
    raise RuntimeError(f'{label}=FAIL last={last}')


def fixture(kind, n, *, null=False):
    ns = time.time_ns()
    stamp = dt.datetime.fromtimestamp(ns // 10**9, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S') + f'.{ns % 10**9:09d}Z'
    p = dict(source_id=SOURCE, schema_version=1, timestamp_utc=stamp,
             message_id=hashlib.sha256(f'{kind}:{n}:{ns}'.encode()).hexdigest())
    if kind == 'grid':
        p.update(power_mean_w=-360.125, power_min_w=-400.25, power_max_w=-300.5,
                 power_last_w=-350.0, positive_energy_estimate_wh=0.0,
                 negative_energy_estimate_wh=.100125, coverage_s=.9, coverage_fraction=.9,
                 window_start_elapsed_s=1., window_end_elapsed_s=2., sample_count=9,
                 discontinuities=0, quality='partial', sign_convention='unverified')
        if null:
            for k in GRID[:4]: p[k] = None
            p['sample_count'] = 0
    else:
        p.update(values={k: float(i+1) for i,k in enumerate(INV)}, quality='experimental',
                 correlation='candidate-only', sign_convention='unverified', acquisition_mode='cooperative-live')
        p['values']['battery_w'] = -783.125
    return p


def publish(kind, p):
    raw = p if isinstance(p,str) else json.dumps(p, separators=(',',':'))
    run(D+['exec','-i',BROKER,'mosquitto_pub','-h','127.0.0.1','-q','1', '-t',f'vatiolens/v1/{SOURCE}/{kind}/telemetry','-s'],raw)


def has(kind, p):
    return any(x['message_id']==p['message_id'] for x in rows(kind))


def verify(kind,p):
    found = [x for x in rows(kind) if x['message_id']==p['message_id']]
    assert len(found)==1, 'deduplication failed'
    row=found[0]
    fields = {k:p[k] for k in GRID} if kind=='grid' else {**p['values'], **{k:p[k] for k in META}}
    fields.update(schema_version=1,message_id=p['message_id'])
    assert len(fields)==(16 if kind=='grid' else 24)
    assert all(row[k]==v for k,v in fields.items()), 'field mismatch'
    assert row['payload']==p and row['timestamp_utc']==p['timestamp_utc']
    seconds,frac=p['timestamp_utc'].split('.')
    ns=int(dt.datetime.fromisoformat(seconds+'+00:00').timestamp())*10**9+int(frac[:-1])
    assert row['observed_ns']==ns
    stored=dt.datetime.fromisoformat(row['observed_at'])
    assert stored.microsecond==(ns%10**9)//1000
    print(f'{kind.upper()}_FIELDS_VERIFIED={len(fields)}',flush=True)


def denied(sql, role):
    p=query('BEGIN; '+sql+'; ROLLBACK;',role,check=False)
    assert p.returncode and '42501' in p.stderr, 'negative privilege test did not fail with permission denied'


def subscribed():
    state=inspect(ING)['State']
    if not state['Running']: return False
    p=run(D+['logs','--since',state['StartedAt'],ING])
    return 'MQTT_SUBSCRIBED qos=1' in p.stdout+p.stderr


def main():
    db=inspect(DB); ing=inspect(ING); broker=inspect(BROKER)
    assert db['Config']['Labels']['com.docker.compose.project']==P and ing['Config']['Labels']['com.docker.compose.project']==P
    assert broker['Config']['Labels']['vatiolens.test']==P
    assert not db['HostConfig']['PortBindings'] and not ing['HostConfig']['PortBindings']
    dbnets=set(db['NetworkSettings']['Networks']); ingnets=set(ing['NetworkSettings']['Networks']); brokernets=set(broker['NetworkSettings']['Networks'])
    assert len(dbnets)==1 and dbnets<ingnets and not dbnets&brokernets and len(ingnets&brokernets)==1
    sqlnet=next(iter(dbnets)); assert json.loads(run(D+['network','inspect',sqlnet]).stdout)[0]['Internal']
    assert ing['Config']['User']=='65532:65532' and ing['HostConfig']['ReadonlyRootfs'] and 'ALL' in ing['HostConfig']['CapDrop']
    assert any('no-new-privileges' in x for x in ing['HostConfig']['SecurityOpt'])
    print('ISOLATION_AND_RUNTIME_SECURITY=PASS')
    assert scalar("SELECT count(*) FROM timescaledb_information.hypertables WHERE hypertable_schema='telemetry' AND hypertable_name IN ('grid_telemetry','inverter_telemetry')")=='2'
    assert scalar("SELECT count(*) FROM telemetry.schema_migrations WHERE version=1")=='1'
    print('HYPERTABLES_AND_MIGRATION=PASS')
    wait('MQTT_SUBACK',subscribed)
    grid=fixture('grid',1); inv=fixture('inverter',1); nullable=fixture('grid',2,null=True)
    publish('grid',grid);publish('inverter',inv);publish('grid',nullable)
    publish('grid',grid);publish('inverter',inv)
    conflict=dict(grid,power_mean_w=999.)
    publish('grid',conflict);publish('grid','{}')
    wait('DUAL_SYNTHETIC_INGEST',lambda:has('grid',grid) and has('grid',nullable) and has('inverter',inv))
    wait('REJECTIONS',lambda:scalar("SELECT count(*) FROM telemetry.rejected_messages WHERE reason IN ('identity_conflict','source_mismatch')")=='2')
    verify('grid',grid);verify('grid',nullable);verify('inverter',inv)
    assert len(rows('grid'))==2 and len(rows('inverter'))==1
    print('DUPLICATE_CONFLICT_NULL_NANOSECOND=PASS')
    for sql in ('SELECT payload FROM telemetry.grid_telemetry','UPDATE telemetry.grid_telemetry SET quality=\'bad\' WHERE false','DELETE FROM telemetry.grid_telemetry WHERE false','CREATE TABLE telemetry.forbidden(id int)','CREATE TABLE public.forbidden(id int)'):
        denied(sql,'writer')
    assert query('SET ROLE vatiolens_reader; SELECT count(*) FROM telemetry.grid_telemetry').stdout.splitlines()[-1]=='2'
    denied("SET ROLE vatiolens_reader; UPDATE telemetry.grid_telemetry SET quality='bad' WHERE false",'postgres')
    denied('SET ROLE vatiolens_reader; SELECT * FROM telemetry.rejected_messages','postgres')
    assert scalar("SELECT count(*) FROM pg_roles WHERE rolname IN ('vatiolens_reader','vatiolens_writer') AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls")=='2'
    print('ROLE_POSITIVE_NEGATIVE=PASS')
    # SQL outage: a persistent MQTT session holds unacknowledged QoS 1 messages.
    run(C+['stop','svc-timescaledb'],timeout=90)
    g3=fixture('grid',3);i3=fixture('inverter',3)
    publish('grid',g3);publish('inverter',i3)
    wait('SQL_FAILURE_OBSERVED',lambda:'SQL_RETRY' in run(D+['logs',ING]).stderr,seconds=40)
    run(C+['start','svc-timescaledb'],timeout=90)
    wait('SQL_OUTAGE_RECOVERY',lambda:has('grid',g3) and has('inverter',i3),seconds=180)
    verify('grid',g3);verify('inverter',i3)
    # Broker outage: this is a private broker, never the existing shared service.
    started=inspect(ING)['State']['StartedAt']
    run(D+['stop',BROKER],timeout=45)
    wait('MQTT_FAILURE_OBSERVED',lambda:inspect(ING)['State']['StartedAt']!=started or not inspect(ING)['State']['Running'],seconds=60)
    run(D+['start',BROKER])
    wait('MQTT_RECONNECT',lambda:inspect(ING)['State']['Running'] and inspect(ING)['State']['StartedAt']!=started and subscribed(),seconds=120)
    g4=fixture('grid',4);i4=fixture('inverter',4)
    publish('grid',g4);publish('inverter',i4)
    wait('MQTT_OUTAGE_RECOVERY',lambda:has('grid',g4) and has('inverter',i4),seconds=120)
    verify('grid',g4);verify('inverter',i4)
    # Re-run bootstrap against existing dedicated data and compare credentials without showing them.
    before=hashlib.sha256(Path('.env').read_bytes()).digest()
    run(['bash','bootstrap.sh'],timeout=240)
    assert hashlib.sha256(Path('.env').read_bytes()).digest()==before
    assert len(rows('grid'))==4 and len(rows('inverter'))==3
    print('BOOTSTRAP_IDEMPOTENCE=PASS')
    run(['bash','backup.sh'],timeout=120)
    assert len(list(Path('backups').glob('*.dump')))==1
    print('LOGICAL_BACKUP=PASS (TOC validated; restore not exercised)')
    print('ISOLATED_RUNTIME_GATE=PASS')


if __name__=='__main__':
    try: main()
    except (AssertionError,RuntimeError,sp.TimeoutExpired,ValueError,KeyError) as e:
        print(f'ISOLATED_RUNTIME_GATE=FAIL {type(e).__name__}: {e}',file=sys.stderr)
        sys.exit(1)
