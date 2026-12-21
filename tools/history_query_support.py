"""Fixed reference-source contract and explicit Influx query helpers.
Extracted from the historical reference implementation; no implicit site discovery.
"""
import csv
import datetime as dt
import io
import json
import re
import urllib.error
import urllib.request
import urllib.parse
from grafana_query_support import NoRedirect

GRID='power_mean_w power_min_w power_max_w power_last_w positive_energy_estimate_wh negative_energy_estimate_wh coverage_s coverage_fraction window_start_elapsed_s window_end_elapsed_s sample_count discontinuities quality sign_convention schema_version message_id'.split()

INV='battery_a battery_charge_daily_kwh battery_discharge_daily_kwh battery_soc_pct battery_temp_c battery_v battery_w grid_bought_daily_kwh grid_hz grid_sold_daily_kwh grid_v grid_w inverter_w load_daily_kwh load_w pv1_w pv2_w pv_daily_kwh quality correlation sign_convention acquisition_mode schema_version message_id'.split()

SOURCES=(('grid_telemetry','grid-meter-01','power_mean_w',30,GRID,3),('inverter_telemetry','inverter-01','battery_soc_pct',120,INV,2))

def csv_rows(text):
    header=None
    for row in csv.reader(io.StringIO(text)):
        if not row or row[0].startswith('#'):continue
        if 'error' in row and 'reference' in row:raise RuntimeError('Influx returned query error')
        if '_time' in row and '_value' in row:
            header=row;continue
        if header is not None and len(row)==len(header):yield dict(zip(header,row))

def query(ctx,flux):
    if not isinstance(ctx, (tuple, list)) or len(ctx) != 2 or not all(isinstance(x,str) for x in ctx):
        raise ValueError('explicit Influx endpoint and scoped read token required')
    url,token=ctx
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.fragment or not token or '\r' in token or '\n' in token:
        raise ValueError('invalid Influx query context')
    req=urllib.request.Request(url,method='POST',data=json.dumps({'query':flux,'type':'flux','dialect':{'header':True,'annotations':['datatype','group','default'],'dateTimeFormat':'RFC3339Nano'}}).encode(),headers={'Authorization':'Token '+token,'Accept':'text/csv','Content-Type':'application/json'})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    try:
        with opener.open(req,timeout=30) as r:
            raw=r.read(8*1024*1024+1)
            if len(raw)>8*1024*1024:raise RuntimeError('Influx response too large')
    except urllib.error.HTTPError as e:raise RuntimeError(f'Influx read query HTTP {e.code}') from None
    except OSError as e:raise RuntimeError('Influx read query unavailable') from None
    return list(csv_rows(raw.decode()))

def ns(stamp):
    m=re.fullmatch(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})',stamp)
    if not m:raise ValueError('invalid timestamp in data source')
    t=dt.datetime.fromisoformat(m[1]+('+00:00' if m[3]=='Z' else m[3]))
    return int(t.timestamp())*10**9+int((m[2] or '').ljust(9,'0'))
