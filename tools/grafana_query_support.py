"""Portable Grafana query validation and HTTP redirect protection.
No Docker, credentials, site discovery or deployment operations.
"""
import math
import time
import urllib.request

DS_UID = 'vatiolens-timescale-v1'

DASH_UID = 'vatiolens-energy-sql-v1'

def need(condition, reason):
    if not condition: raise RuntimeError(reason)

def rows(result):
    need(not result.get('error') and result.get('status',200)<400,'Grafana query result error')
    vals=[]
    for frame in result.get('frames',[]):
        for field,col in zip(frame.get('schema',{}).get('fields',[]),frame.get('data',{}).get('values',[])):
            if field.get('type')=='number':
                vals.extend(v for v in col if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v))
    return vals

def query_gate(api, dashboard):
    now=int(time.time()*1000); stop=(now-20000)//60000*60000; start=stop-600000
    count=0; failed=0
    for p in dashboard['panels']:
        for target in p.get('targets',[]):
            count+=1
            q=dict(target,intervalMs=60000,maxDataPoints=10)
            try:
                obj=api.call('/api/ds/query',{'from':str(start),'to':str(stop),'queries':[q]})
                values=rows(obj['results'][target['refId']])
                ok=bool(values) and (p['id'] not in (31,32,35,36) or all(v==1 for v in values))
                if p['type']=='timeseries': ok=ok and len(values)<=1502
                print(f"GRAFANA_PANEL {p['id']} {target['refId']} numeric_count={len(values)} {'PASS' if ok else 'FAIL'}",flush=True)
            except (RuntimeError,ValueError,KeyError,OSError,TypeError) as e:
                ok=False; print(f"GRAFANA_PANEL {p['id']} {target['refId']} FAIL {type(e).__name__}",flush=True)
            failed+=not ok
    print(f'GRAFANA_RUNTIME_GATE targets={count} failures={failed}',flush=True)
    need(count==35 and failed==0,'Grafana query gate failed')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
