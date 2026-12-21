#!/usr/bin/env python3
"""Destructive/recreation tests only in a freshly allocated disposable project."""
import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import subprocess as sp
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from bootstrap import Stack, need, token

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'deploy/standalone'))
from mqtt_probe import MQTT
sys.path.insert(0,str(ROOT/'tools'))
from grafana_query_support import query_gate, DASH_UID, DS_UID, NoRedirect

SOURCES = {'grid':'grid-meter-01','inverter':'inverter-01'}
INV = 'battery_a battery_charge_daily_kwh battery_discharge_daily_kwh battery_soc_pct battery_temp_c battery_v battery_w grid_bought_daily_kwh grid_hz grid_sold_daily_kwh grid_v grid_w inverter_w load_daily_kwh load_w pv1_w pv2_w pv_daily_kwh'.split()


def fixture(kind, ns):
    stamp = dt.datetime.fromtimestamp(ns//10**9,dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')+f'.{ns%10**9:09d}Z'
    p = dict(source_id=SOURCES[kind],schema_version=1,timestamp_utc=stamp,message_id=hashlib.sha256(f'{kind}:{ns}'.encode()).hexdigest())
    if kind=='grid':
        p.update(power_mean_w=-360.125,power_min_w=-400.25,power_max_w=-300.5,power_last_w=-350.0,
                 positive_energy_estimate_wh=0.,negative_energy_estimate_wh=.100125,coverage_s=.9,coverage_fraction=.9,
                 window_start_elapsed_s=1.,window_end_elapsed_s=2.,sample_count=9,discontinuities=0,quality='partial',sign_convention='unverified')
    else:
        p.update(values={k:float(i+1) for i,k in enumerate(INV)},quality='experimental',correlation='candidate-only',sign_convention='unverified',acquisition_mode='cooperative-live')
        p['values']['battery_w']=-783.125
    return p


def wait(label, f, seconds=100):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:
            if f():
                print(label+'=PASS',flush=True);return
        except (OSError,ValueError,RuntimeError,EOFError,AssertionError): pass
        time.sleep(2)
    raise RuntimeError(label+' timeout')


def request(port,path,auth=None,method='GET',body=None):
    headers={'Accept':'application/json'}
    if auth:headers['Authorization']=auth
    if body is not None:headers['Content-Type']='application/json'
    req=urllib.request.Request(f'http://127.0.0.1:{port}'+path,headers=headers,method=method,data=json.dumps(body).encode() if body is not None else None)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    try:
        with opener.open(req,timeout=25) as r:
            raw=r.read(8*1024*1024+1);need(len(raw)<=8*1024*1024,'response too large')
            return r.status,json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:return e.code,None


def publish(stack,kind,p):
    raw=json.dumps(p,separators=(',',':')).encode()
    with MQTT(stack.port('mosquitto',1883)) as c:
        need(c.connect('vatiolens-'+kind,stack.values['MQTT_'+kind.upper()+'_PASSWORD'])==0,'publisher auth')
        need(c.publish(f'vatiolens/v1/{SOURCES[kind]}/{kind}/telemetry',raw) in (0,16),'publish failed')
    return raw


def check_rows(stack,fixtures):
    for kind,p,raw in fixtures:
        mid=p['message_id']
        text=stack.sql(f"SELECT row_to_json(t) FROM telemetry.{kind}_telemetry t WHERE message_id='{mid}';")
        if not text:return False
        r=json.loads(text)
        fields={k:v for k,v in p.items() if k not in ('values','timestamp_utc','source_id')}
        fields.update(p.get('values',{}))
        need(all(r[k]==v for k,v in fields.items()),'field mismatch')
        need(r['source_id']==p['source_id'] and r['payload']==p and r['payload_sha256']==hashlib.sha256(raw).hexdigest() and r['timestamp_utc']==p['timestamp_utc'] and r['record_origin']=='mqtt','provenance mismatch')
        stamp,frac=p['timestamp_utc'].split('.')
        need(r['observed_ns']==int(dt.datetime.fromisoformat(stamp+'+00:00').timestamp())*10**9+int(frac[:-1]),'nanosecond mismatch')
        need(dt.datetime.fromisoformat(r['observed_at']).microsecond==int(frac[:-1])//1000,'SQL timestamp resolution mismatch')
    return True


def fingerprint(stack):
    return tuple(stack.sql(f"SELECT count(*)::text || ':' || md5(coalesce(string_agg(md5(to_jsonb(t)::text),',' ORDER BY observed_at,source_id,message_id),'')) FROM telemetry.{k}_telemetry t;") for k in SOURCES)


def security(stack,observability):
    infos=[json.loads(stack.run(stack.d+['inspect',c]))[0] for c in stack.ids()]
    services={i['Config']['Labels']['com.docker.compose.service']:i for i in infos}
    need(set(services)==({'mosquitto','timescaledb','ingestor','postgrest'}|({'grafana'} if observability else set())),'unexpected services')
    for s,i in services.items():
        need(i['State']['Running'],'service stopped')
        bindings=i['HostConfig']['PortBindings'] or {}
        need(all(b['HostIp']=='127.0.0.1' for v in bindings.values() for b in v),'non-loopback port')
        if s in ('timescaledb','ingestor'):need(not bindings,'internal port published')
        if s in ('ingestor','postgrest'):
            need(i['Config']['User']=='65532:65532' and i['HostConfig']['ReadonlyRootfs'] and 'ALL' in i['HostConfig']['CapDrop'],'unsafe runtime')
    networks={s:set(i['NetworkSettings']['Networks']) for s,i in services.items()}
    sql=next(iter(networks['timescaledb']))
    need(len(networks['timescaledb'])==1 and sql not in networks['mosquitto'] and sql in networks['ingestor'] and sql in networks['postgrest'],'SQL network boundary')
    need(json.loads(stack.run(stack.d+['network','inspect',sql]))[0]['Internal'],'SQL network not internal')
    print('ISOLATION_NETWORKS=PASS',flush=True)
    port=stack.port('mosquitto',1883)
    print('MQTT_LOOPBACK_PORT=PASS',flush=True)
    def broker_ready():
        with MQTT(port) as c:
            return c.connect('vatiolens-grid',stack.values['MQTT_GRID_PASSWORD']) == 0
    wait('MQTT_AUTHENTICATED_READY',broker_ready)
    with MQTT(port) as c:need(c.connect()!=0,'anonymous MQTT accepted')
    with MQTT(port) as c:
        need(c.connect('vatiolens-grid',stack.values['MQTT_GRID_PASSWORD'])==0,'grid auth')
        need(c.publish('vatiolens/v1/inverter-01/inverter/telemetry',b'{}')==0x87,'cross-source MQTT write accepted')
    with MQTT(port) as c:
        need(c.connect('vatiolens-ingestor',stack.values['MQTT_INGESTOR_PASSWORD'])==0,'ingestor auth')
        need(c.publish('vatiolens/v1/grid-meter-01/grid/telemetry',b'{}')==0x87,'ingestor MQTT write accepted')
    print('MQTT_NEGATIVE_WRITE_ACL=PASS',flush=True)
    roles=['vatiolens_writer','vatiolens_api_reader','vatiolens_api_authenticator']+(['vatiolens_grafana'] if observability else [])
    for role in roles:
        for table in ('grid_telemetry','inverter_telemetry'):
            rel='telemetry.'+table
            privileges='UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER' if role=='vatiolens_writer' else 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'
            need(stack.sql(f"SELECT has_table_privilege('{role}','{rel}','{privileges}') OR has_any_column_privilege('{role}','{rel}','UPDATE,REFERENCES');")=='f','unexpected SQL write privilege')
            if role!='vatiolens_writer':need(stack.sql(f"SELECT has_any_column_privilege('{role}','{rel}','INSERT');")=='f','unexpected column INSERT')
            need(stack.sql(f"SELECT has_column_privilege('{role}','{rel}','payload','SELECT');")=='f','raw payload exposed')
    print('SQL_STANDALONE_ISOLATION_ACL=PASS',flush=True)


def api_gate(stack, sources=SOURCES):
    port=stack.port('postgrest',3000); good='Bearer '+token(stack.values)
    wait('API_READY',lambda:request(port,'/grid_latest',good)[0]==200)
    for auth in (None,'Bearer '+token(stack.values,exp=int(time.time())-600),'Bearer '+token(stack.values,aud='wrong'),'Bearer '+token(stack.values,role='postgres')):
        need(request(port,'/grid_latest',auth)[0] in (401,403),'API authentication rejection')
    before=fingerprint(stack)
    for kind in sources:
        code,rows=request(port,'/'+kind+'_latest',good);need(code==200 and rows,'API latest missing')
        row=rows[0];mid=row['message_id']
        expected=json.loads(stack.sql(f"SELECT row_to_json(t) FROM api_v1.{kind}_history t WHERE message_id='{mid}';"))
        for k in ('observed_at','received_at'):
            need(dt.datetime.fromisoformat(row.pop(k))==dt.datetime.fromisoformat(expected.pop(k)),'API timestamp mismatch')
        need(row==expected,'API SQL mismatch')
        path='/'+kind+'_history?message_id=eq.'+mid
        field='power_mean_w' if kind=='grid' else 'battery_soc_pct'
        for method in ('POST','PATCH','DELETE','PUT'):
            need(request(port,path,good,method,None if method=='DELETE' else {field:42})[0]==405,'API write policy')
        stamp=dt.datetime.now(dt.timezone.utc)
        q=urllib.parse.urlencode(dict(p_source=sources[kind],p_from=(stamp-dt.timedelta(minutes=15)).isoformat(),p_to=stamp.isoformat(),p_bucket_seconds=60))
        code,data=request(port,'/rpc/'+kind+'_buckets?'+q,good);need(code==200 and data,'API aggregate')
    from zoneinfo import ZoneInfo
    day=dt.datetime.now(ZoneInfo('Europe/Madrid')).date()
    q=urllib.parse.urlencode(dict(p_source=sources['inverter'],p_from=str(day),p_to=str(day+dt.timedelta(days=1))))
    code,data=request(port,'/rpc/inverter_daily?'+q,good);need(code==200 and data,'API daily')
    need(fingerprint(stack)==before,'API write changed data')
    need(request(port,'/rejected_messages',good)[0]==404,'private relation exposed')
    print('SQL_STANDALONE_API=PASS',flush=True)


class Grafana:
    def __init__(self,stack):
        self.port=stack.port('grafana',3000)
        self.auth='Basic '+base64.b64encode(('admin:'+stack.values['GRAFANA_PASSWORD']).encode()).decode()
    def call(self,path,data=None):
        code,body=request(self.port,path,self.auth,'POST' if data is not None else 'GET',data)
        need(code==200,'Grafana HTTP '+str(code));return body


def grafana_gate(stack):
    g=Grafana(stack)
    wait('GRAFANA_READY',lambda:g.call('/api/health')['database']=='ok')
    ds=g.call('/api/datasources/uid/'+DS_UID)
    need(ds['user']=='vatiolens_grafana' and ds['url']=='timescaledb:5432' and ds['secureJsonFields']['password'],'Grafana datasource')
    data=g.call('/api/dashboards/uid/'+DASH_UID);need(data['meta']['provisioned'],'Grafana dashboard not provisioned')
    query_gate(g,data['dashboard'])


def run_gate(stack):
    need(stack.project.startswith('vatiolens-test-'),'test project required')
    need(not stack.ids() and not (stack.here/'.env').exists(),'fresh test workspace required')
    # Enforce disposable project and dynamic loopback ports even if shell exports other values.
    for k in ('MQTT_PORT','API_PORT','GRAFANA_PORT'):os.environ[k]='0'
    print('STANDALONE_PHASE=minimal-bootstrap',flush=True)
    stack.bootstrap('minimal')
    print('STANDALONE_PHASE=minimal-security',flush=True)
    security(stack,False)
    def subscribed():
        return b'MQTT_SUBSCRIBED qos=1' in stack.compose('logs','--no-color','ingestor')
    wait('INGESTOR_SUBSCRIBED',subscribed)
    print('STANDALONE_PHASE=initial-ingestion',flush=True)
    fixtures=[]
    ns=time.time_ns()-2*10**9
    for k in SOURCES:
        for i in range(12):
            p=fixture(k,ns-i*60*10**9);fixtures.append((k,p,publish(stack,k,p)))
    wait('ALL_FIELDS_AND_TIMESTAMPS',lambda:check_rows(stack,fixtures))
    need(all(stack.sql(f'SELECT count(*) FROM telemetry.{k}_telemetry;')=='12' for k in SOURCES),'unexpected initial row count')
    before=fingerprint(stack)
    for k,p,_ in fixtures[:1]:publish(stack,k,p)
    time.sleep(3);need(fingerprint(stack)==before,'MQTT duplicate inserted')
    print('MQTT_DEDUP=PASS',flush=True)
    print('STANDALONE_PHASE=minimal-api',flush=True)
    api_gate(stack)
    env_hash=hashlib.sha256((stack.here/'.env').read_bytes()).hexdigest()
    print('STANDALONE_PHASE=observability-bootstrap',flush=True)
    stack.bootstrap('observability')
    print('STANDALONE_PHASE=observability-security',flush=True)
    security(stack,True);wait('INGESTOR_SUBSCRIBED_OBSERVABILITY',subscribed)
    # Refresh the live values after any image pulls/rebuilds; historical bins remain populated below.
    def refresh():
        ns=time.time_ns()-2*10**9
        for k in SOURCES:
            for i in range(11):
                p=fixture(k,ns-i*60*10**9);fixtures.append((k,p,publish(stack,k,p)))
        wait('REFRESH_INGESTION',lambda:check_rows(stack,fixtures[-22:]))
    print('STANDALONE_PHASE=observability-runtime',flush=True)
    refresh();grafana_gate(stack);api_gate(stack)
    before=fingerprint(stack)
    print('STANDALONE_PHASE=idempotence',flush=True)
    stack.bootstrap('observability')
    need(hashlib.sha256((stack.here/'.env').read_bytes()).hexdigest()==env_hash and fingerprint(stack)==before,'bootstrap altered persistent data or credentials')
    print('BOOTSTRAP_IDEMPOTENCE=PASS',flush=True)
    print('STANDALONE_PHASE=recreation',flush=True)
    stack.compose('--profile','observability','up','-d','--force-recreate','--wait','--wait-timeout','180')
    stack.wait_broker()
    security(stack,True)
    need(fingerprint(stack)==before,'recreation altered persisted rows')
    wait('INGESTOR_RECONNECTED',subscribed)
    refresh();grafana_gate(stack);api_gate(stack)
    print('SQL_STANDALONE_RECREATE=PASS',flush=True)
    print('SQL_STANDALONE_GATE=PASS',flush=True)


if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser();p.add_argument('--project',required=True);a=p.parse_args()
    try:run_gate(Stack(a.project))
    except (RuntimeError,ValueError,OSError,AssertionError,sp.TimeoutExpired) as e:
        print('SQL_STANDALONE_GATE=FAIL',type(e).__name__,str(e) if isinstance(e,RuntimeError) else '',file=sys.stderr,flush=True);sys.exit(1)
