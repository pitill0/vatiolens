"""Query every provisioned diagnostics target against known grid fixture rows."""
import math
from grafana_query_support import rows, need
from build_grid_sql_dashboard import UID


def diagnostic_gate(api, samples, start_ms, stop_ms):
    obj=api.call('/api/dashboards/uid/'+UID)
    need(obj['meta']['provisioned'],'grid diagnostics not provisioned')
    need(bool(samples),'no diagnostic fixture rows')
    p=sorted(samples,key=lambda r:r['timestamp_utc'])
    expected={1:[p[-1]['power_last_w']],2:[sum(x['power_mean_w'] for x in p)/len(p)],3:[min(x['power_min_w'] for x in p)],4:[max(x['power_max_w'] for x in p)],6:[sum(x['positive_energy_estimate_wh'] for x in p)/1000],7:[sum(x['negative_energy_estimate_wh'] for x in p)/1000],11:[sum(x['discontinuities'] for x in p)],12:[len(p)]}
    series={5:('power_mean_w','power_min_w','power_max_w'),8:('positive_energy_estimate_wh','negative_energy_estimate_wh'),9:('coverage_fraction',),10:('sample_count',)}
    count=0
    for panel in obj['dashboard']['panels']:
        pid=panel['id']
        for i,t in enumerate(panel['targets']):
            q=dict(t,intervalMs=60000,maxDataPoints=1000)
            result=api.call('/api/ds/query',{'from':str(start_ms),'to':str(stop_ms),'queries':[q]})
            values=rows(result['results'][t['refId']]);count+=1
            if pid==13:
                ok=len(values)==1 and 0<=values[0]<1800
            else:
                want=[x[series[pid][i]] for x in p] if pid in series else expected[pid]
                ok=len(values)==len(want) and all(math.isclose(a,b,rel_tol=1e-8,abs_tol=1e-8) for a,b in zip(values,want))
            print(f'GRID_SQL_PANEL {pid} {t["refId"]} {"PASS" if ok else "FAIL"}',flush=True)
            need(ok,'grid diagnostics fixture mismatch')
    need(count==16,'unexpected grid diagnostics targets')
    print('GRID_SQL_RUNTIME_GATE=PASS targets=16',flush=True)
