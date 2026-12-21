#!/usr/bin/env python3
import base64,datetime as dt,hashlib,hmac,json,os,subprocess as sp,time,urllib.request,urllib.error,urllib.parse
from pathlib import Path
import sys
assert sys.argv[1:] in (['--isolated'], ['--production']), 'explicit test mode required'
isolated = sys.argv[1] == '--isolated'
D=['sudo','docker'] if os.getenv('VATIOLENS_SUDO')=='1' else ['docker']
v=dict(x.split('=',1) for x in Path(__file__).with_name('.env').read_text().splitlines())
def token(**claims):
 def enc(x):return base64.urlsafe_b64encode(x).rstrip(b'=')
 c=dict(role='vatiolens_api_reader',aud='vatiolens-api',exp=int(time.time())+600);c.update(claims)
 b=enc(b'{"alg":"HS256","typ":"JWT"}')+b'.'+enc(json.dumps(c).encode())
 return (b+b'.'+enc(hmac.new(v['API_JWT_SECRET'].encode(),b,hashlib.sha256).digest())).decode()
d=json.loads(sp.check_output(D+['inspect',v['POSTGREST_CONTAINER']]))[0]
assert not d['HostConfig']['PortBindings'] and d['HostConfig']['ReadonlyRootfs'] and 'ALL' in d['HostConfig']['CapDrop']
assert set(d['NetworkSettings']['Networks'])=={v['SQL_NETWORK']}
assert (v['API_DB_HOST'] != 'svc-timescaledb' and v['POSTGREST_CONTAINER'] != 'svc-postgrest') if isolated else (v['API_DB_HOST'] == 'svc-timescaledb' and v['POSTGREST_CONTAINER'] == 'svc-postgrest')
ip=d['NetworkSettings']['Networks'][v['SQL_NETWORK']]['IPAddress']
base='http://'+ip+':3000'; opener=urllib.request.build_opener(urllib.request.ProxyHandler({})); good=token()
def req(path,t=good,method='GET',body=None):
 h={'Accept':'application/json'}
 if t:h['Authorization']='Bearer '+t
 if body is not None:h['Content-Type']='application/json'
 r=urllib.request.Request(base+path,headers=h,method=method,data=None if body is None else json.dumps(body).encode())
 try:
  with opener.open(r,timeout=10) as f:return f.status,json.loads(f.read()) if f.status!=204 else None
 except urllib.error.HTTPError as e:return e.code,None
for i in range(60):
 try:
  if req('/grid_latest')[0]==200:break
 except OSError:pass
 time.sleep(2)
else:raise SystemExit('API readiness failed')
for t in (None, token(exp=int(time.time())-600),token(aud='wrong'),token(role='postgres'),token(exp=None),good[:-5]+'abcde'):
 assert req('/grid_latest',t)[0] in (401,403), 'authentication rejection failed'
def sql_value(query):
 return sp.check_output(D+['exec',v['API_DB_HOST'],'psql','-X','-U','postgres','-d','vatiolens','-v','ON_ERROR_STOP=1','-At','-c',query]).decode().strip()
# Independent effective privileges, including column grants and inherited rights.
privileges = sql_value("""SELECT count(*) FROM (VALUES
 ('vatiolens_api_reader'),('vatiolens_api_authenticator'),('vatiolens_api_owner')) AS roles(r)
 CROSS JOIN (VALUES ('api_v1.grid_history'),('api_v1.inverter_history'),('api_v1.grid_latest'),('api_v1.inverter_latest'),('telemetry.grid_telemetry'),('telemetry.inverter_telemetry')) AS rels(t)
 WHERE (r <> 'vatiolens_api_owner' OR t LIKE 'telemetry.%') AND
 (has_table_privilege(r,t,'INSERT,UPDATE,DELETE,TRUNCATE') OR has_any_column_privilege(r,t,'INSERT,UPDATE'))""")
assert privileges=='0', 'unexpected SQL write privileges'
print('SQL_WRITE_PRIVILEGES_DENIED=PASS',flush=True)
for name in ('grid','inverter'):
 status,rows=req('/'+name+'_latest');assert status==200 and rows,name
 assert isinstance(rows[0]['observed_ns'],str)
 row=rows[0]; stamp_text=row['observed_at']; mid=row['message_id']; assert len(mid)==64 and all(c in '0123456789abcdef' for c in mid)
 sql=f"SELECT row_to_json(t) FROM api_v1.{name}_history t WHERE message_id='{mid}'"
 expected=json.loads(sp.check_output(D+['exec',v['API_DB_HOST'],'psql','-X','-U','postgres','-d','vatiolens','-At','-c',sql]))
 for k in ('observed_at','received_at'):
  assert dt.datetime.fromisoformat(row.pop(k))==dt.datetime.fromisoformat(expected.pop(k))
 assert row==expected, 'API/SQL value mismatch'
 row=rows[0]; row['observed_at']=stamp_text
 t0=time.monotonic(); assert req('/'+name+'_latest')[0]==200
 print(f'API_{name.upper()}_LATENCY_MS={(time.monotonic()-t0)*1000:.1f}')
 assert req('/'+name+'_history?limit=2')[0]==200
 if isolated:
  # The restored database has no live writer. Check the entire table before/after.
  table='telemetry.'+name+'_telemetry'
  fingerprint=f"SELECT count(*)::text || ':' || md5(coalesce(string_agg(md5(to_jsonb(t)::text),',' ORDER BY observed_at,source_id,message_id),'')) FROM {table} t"
  baseline=sql_value(fingerprint)
  path='/'+name+'_history?'+urllib.parse.urlencode(dict(message_id='eq.'+mid))
  field='power_mean_w' if name=='grid' else 'battery_soc_pct'
  replacement=42 if row[field]!=42 else 43
  for method,body in [('POST',{field:replacement}),('PATCH',{field:replacement}),('DELETE',None),('PUT',{field:replacement})]:
   code,_=req(path,method=method,body=body)
   print(f'API_WRITE_DENIAL {name} {method} HTTP={code}',flush=True)
   assert code in (400,401,403,405), (name,method,code)
   assert sql_value(fingerprint)==baseline, (name,method,'table changed')
  # A nonempty PATCH must be explicitly rejected, not merely malformed.
  code,_=req(path,method='PATCH',body={field:replacement})
  assert code in (403,405), (name,'PATCH policy',code)
  assert sql_value(fingerprint)==baseline
  print(f'API_{name.upper()}_DATA_UNCHANGED=PASS',flush=True)
 else:
  print(f'API_{name.upper()}_LIVE_WRITE_PROBE=SKIPPED (isolated gate covers writes)',flush=True)
 stamp=dt.datetime.fromisoformat(rows[0]['observed_at']); start=stamp-dt.timedelta(minutes=5); end=stamp+dt.timedelta(seconds=1)
 q=urllib.parse.urlencode(dict(p_source=rows[0]['source_id'],p_from=start.isoformat(),p_to=end.isoformat(),p_bucket_seconds=60))
 status,buckets=req('/rpc/'+name+'_buckets?'+q);assert status==200 and buckets,(name,status)
 if name=='inverter':
  from zoneinfo import ZoneInfo
  day=stamp.astimezone(ZoneInfo('Europe/Madrid')).date();q=urllib.parse.urlencode(dict(p_source=rows[0]['source_id'],p_from=str(day),p_to=str(day+dt.timedelta(days=1))))
  status,daily=req('/rpc/inverter_daily?'+q);assert status==200 and daily,status
 assert req('/rpc/'+name+'_buckets?p_source=x&p_from=2026-01-01&p_to=2026-12-01&p_bucket_seconds=60')[0]==400
assert req('/rejected_messages')[0]==404
print('API_AUTH_READ_AGGREGATION_NEGATIVE=PASS')
