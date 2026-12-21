#!/usr/bin/env python3
"""Replay deterministic Go model frames into a dedicated synthetic-only SQL project."""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
import subprocess as sp
import time
from contextlib import ExitStack

from bootstrap import Stack, ROOT, need
from demo_assets import SOURCES, PHYSICAL
from smoke import MQTT, wait, security

SCENARIOS = ('sunny', 'cloudy', 'high-consumption', 'winter')
CAPACITY = 10000.0
WARMUP = 12 * 3600


def payloads(frames, samples, spacing, end_ns, scenario, seed):
    """Select one-second windows; sparse replay is not continuous coverage."""
    totals = dict(pv_daily_kwh=0., load_daily_kwh=0., grid_bought_daily_kwh=0.,
                  grid_sold_daily_kwh=0., battery_charge_daily_kwh=0., battery_discharge_daily_kwh=0.)
    result = []
    i = -1
    first = WARMUP
    last = first + (samples - 1) * spacing
    for i, f in enumerate(frames):
        need(i <= last and f['second'] == i, 'invalid model frame sequence')
        solar, load, battery, grid, soc = (float(f[k]) for k in ('solar_w','load_w','battery_w','grid_w','soc_wh'))
        need(all(math.isfinite(x) for x in (solar,load,battery,grid,soc)) and 0 <= soc <= CAPACITY and solar >= 0 and load >= 0 and abs(grid+solar-load-battery) <= 1e-7, 'invalid model energy balance')
        for key, w in zip(totals, (solar,load,max(grid,0),max(-grid,0),max(battery,0),max(-battery,0))):
            totals[key] += w/3600000
        if i < first or (i-first) % spacing:
            continue
        ns = end_ns - (last-i)*10**9
        stamp = dt.datetime.fromtimestamp(ns//10**9,dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')+f'.{ns%10**9:09d}Z'
        meta = dict(schema_version=1,timestamp_utc=stamp,quality='synthetic',sign_convention='synthetic-import-positive',model_scenario=scenario,model_seed=seed,model_second=i)
        p = dict(meta,source_id=SOURCES['grid'],power_mean_w=grid,power_min_w=grid,power_max_w=grid,power_last_w=grid,
                 positive_energy_estimate_wh=max(grid,0)/3600,negative_energy_estimate_wh=max(-grid,0)/3600,coverage_s=1.,coverage_fraction=1.,
                 window_start_elapsed_s=float(i),window_end_elapsed_s=float(i+1),sample_count=1,discontinuities=0)
        # Electrical auxiliary values are explicit illustrative constants, not modeled measurements.
        v = dict(totals,battery_a=battery/48.,battery_soc_pct=soc/CAPACITY*100,battery_temp_c=25.,battery_v=48.,battery_w=battery,
                 grid_hz=50.,grid_v=230.,grid_w=grid,inverter_w=solar-battery,load_w=load,pv1_w=solar/2,pv2_w=solar/2)
        q = dict(meta,source_id=SOURCES['inverter'],correlation='model-only',acquisition_mode='synthetic-model',values=v)
        for kind, row in (('grid',p),('inverter',q)):
            row['message_id'] = hashlib.sha256(json.dumps(row,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
            raw = json.dumps(row,separators=(',',':'),allow_nan=False).encode()
            result.append((kind,row,raw))
    need(len(result)==samples*2 and i==last, 'model output incomplete')
    return result


def frames(stack, samples, spacing, scenario, seed):
    tag = stack.project+'-grid-demo:local'
    stack.run(stack.d+['build','--build-arg','GO_IMAGE=docker.io/library/golang:1.27.4@sha256:6c84d962396dfb090cedb41e7ec9e9f979888641bb159a317a2bcb11c4f99bd5','--target','grid','-t',tag,'-f',str(ROOT/'deploy/edge/Dockerfile'),str(ROOT)],timeout=1800)
    raw=stack.run(stack.d+['run','--rm','--network','none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges',tag,'demo','-format','reference','-scenario',scenario,'-seed',str(seed),'-seconds',str(WARMUP+(samples-1)*spacing+1)],timeout=180)
    need(len(raw)<32*1024*1024,'model output too large')
    return [json.loads(line) for line in raw.splitlines()]


def demo_acl(stack):
    port=stack.port('mosquitto',1883)
    for kind in SOURCES:
        other=next(k for k in SOURCES if k!=kind)
        with MQTT(port) as c:
            need(c.connect('vatiolens-'+kind,stack.values['MQTT_'+kind.upper()+'_PASSWORD'])==0,'demo publisher auth')
            for source, family in ((PHYSICAL[kind],kind),(SOURCES[other],other)):
                need(c.publish(f'vatiolens/v1/{source}/{family}/telemetry',b'{}')==0x87,'demo publisher ACL allowed foreign source')
    print('DEMO_SOURCE_ACL=PASS',flush=True)


def reconcile(stack, fixtures):
    # check_rows compares only canonical typed fields; model metadata is retained in raw JSON.
    for kind,p,raw in fixtures:
        mid=p['message_id']
        text=stack.sql(f"SELECT row_to_json(t) FROM telemetry.{kind}_telemetry t WHERE message_id='{mid}';")
        if not text:return False
        r=json.loads(text)
        extra={'values','timestamp_utc','source_id','model_scenario','model_seed','model_second'}
        fields={k:v for k,v in p.items() if k not in extra}; fields.update(p.get('values',{}))
        need(all(r[k]==v for k,v in fields.items()),'demo typed field mismatch')
        need(r['source_id']==p['source_id'] and r['payload']==p and r['payload_sha256']==hashlib.sha256(raw).hexdigest() and r['timestamp_utc']==p['timestamp_utc'] and r['record_origin']=='mqtt','demo payload or provenance mismatch')
        stamp,frac=p['timestamp_utc'].split('.')
        need(r['observed_ns']==int(dt.datetime.fromisoformat(stamp+'+00:00').timestamp())*10**9+int(frac[:-1]),'demo timestamp mismatch')
    return True


def run(stack, samples, spacing, scenario, seed, live=False):
    need(stack.demo and 1<=samples<=120 and 1<=spacing<=60 and scenario in SCENARIOS and -(2**63)<=seed<2**63,'invalid demo configuration')
    need(not live or spacing==1,'live demo requires one-second spacing')
    stack.bootstrap('observability')
    security(stack,True);demo_acl(stack)
    wait('DEMO_INGESTOR_SUBSCRIBED',lambda:b'MQTT_SUBSCRIBED qos=1' in stack.compose('logs','--no-color','ingestor'))
    model=frames(stack,samples,spacing,scenario,seed)
    # History ends just before replay starts; live mode aligns model intervals to wall clock.
    end_ns=time.time_ns()-2*10**9+(samples-1)*10**9*int(live)
    fixtures=payloads(model,samples,spacing,end_ns,scenario,seed)
    with ExitStack() as context:
        clients={kind:context.enter_context(MQTT(stack.port('mosquitto',1883))) for kind in SOURCES}
        for kind,c in clients.items():
            need(c.connect('vatiolens-'+kind,stack.values['MQTT_'+kind.upper()+'_PASSWORD'])==0,'demo publisher auth')
        start=time.monotonic()
        for n in range(samples):
            # Pace both historical and live replay. PUBACK is not persistence.
            time.sleep(max(0,start+n-time.monotonic()))
            for kind,p,raw in fixtures[2*n:2*n+2]:
                need(clients[kind].publish(f'vatiolens/v1/{p["source_id"]}/{kind}/telemetry',raw) in (0,16),'demo publish rejected')
    wait('DEMO_SQL_RECONCILIATION',lambda:reconcile(stack,fixtures),seconds=120)
    for kind,source in SOURCES.items():
        need(stack.sql(f"SELECT count(*) FROM telemetry.{kind}_telemetry WHERE source_id<>'{source}';")=='0','foreign source in demo database')
    print(f'DEMO_SQL_GATE=PASS scenario={scenario} samples_per_source={samples} spacing_s={spacing}',flush=True)
    return fixtures


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project',required=True);p.add_argument('--samples',type=int,default=12);p.add_argument('--spacing',type=int,default=60);p.add_argument('--scenario',choices=SCENARIOS,default='sunny');p.add_argument('--seed',type=int,default=42);p.add_argument('--live',action='store_true');a=p.parse_args()
    for key,value in {'MQTT_PORT':'21883','API_PORT':'23001','GRAFANA_PORT':'23000'}.items():
        os.environ.setdefault(key,value)
    stack=Stack(a.project,demo=True)
    run(stack,a.samples,a.spacing,a.scenario,a.seed,a.live)
    print(f'DEMO_READY Grafana=http://127.0.0.1:{stack.port("grafana",3000)} API=http://127.0.0.1:{stack.port("postgrest",3000)}',flush=True)


if __name__=='__main__':
    try:main()
    except (RuntimeError, ValueError, OSError, AssertionError, sp.TimeoutExpired, EOFError) as e:
        raise SystemExit('DEMO_FAIL '+(str(e) if isinstance(e,RuntimeError) else type(e).__name__)) from None
