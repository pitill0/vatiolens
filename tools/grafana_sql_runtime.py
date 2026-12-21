"""Grafana provisioning and configuration comparison library.
Extracted from the historical reference implementation; no implicit site discovery.
"""
import copy
from grafana_query_support import DS_UID, DASH_UID, need, rows, query_gate, NoRedirect

DATABASE = 'svc-timescaledb'

SQL_NET = 'vatiolens-timescale_sql'

NET_KEY = 'vatiolens_sql'

ROLE = 'vatiolens_grafana'

OLD_UID = 'vatiolens-energy-v1'

DASH_PATH = '/api/dashboards/uid/'

DS_PATH = '/api/datasources/uid/'

def override_doc(service, existing=None):
    membership=copy.deepcopy(existing or {})
    membership[NET_KEY]={'gw_priority':-1}
    return {'services':{service:{'networks':membership}},
            'networks':{NET_KEY:{'external':True,'name':SQL_NET}}}

def only_network_added(before, after, service):
    """Reject every effective compose change except the one intended attachment."""
    a=copy.deepcopy(after)
    try:
        net=a['networks'].pop(NET_KEY)
        membership=a['services'][service]['networks'].pop(NET_KEY)
    except (KeyError,AttributeError,TypeError): return False
    return (net.get('external') is True and net.get('name')==SQL_NET and
            isinstance(membership,dict) and membership.get('gw_priority')==-1 and a==before)

def provision_doc(password, org):
    return {'apiVersion':1,'datasources':[{'name':'VatioLens TimescaleDB','uid':DS_UID,
      'type':'grafana-postgresql-datasource','access':'proxy','orgId':org,'isDefault':False,
      'editable':False,'url':DATABASE+':5432','user':ROLE,'secureJsonData':{'password':password},
      'jsonData':{'database':'vatiolens','sslmode':'disable','timescaledb':True,'postgresVersion':1700,
                  'timeInterval':'1s','maxOpenConns':4,'maxIdleConns':2,'maxIdleConnsAuto':False,'connMaxLifetime':300}}]}

if __name__ == "__main__":
    raise SystemExit("Historical site runner is not distributed; use the documented standalone profile.")
