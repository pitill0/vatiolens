#!/usr/bin/env python3
import copy
import json
import unittest
import build_sql_dashboard as b
import grafana_sql_parity as p


class DashboardTests(unittest.TestCase):
    def test_reference_layout(self):
        src=json.loads(b.ORIGINAL.read_text()); dst=b.build(src)
        self.assertEqual(len([x for x in dst['panels'] if x.get('targets')]),31)
        self.assertEqual(sum(len(x.get('targets',[])) for x in dst['panels']),35)
        self.assertNotEqual(src['uid'],dst['uid'])
        for a,z in zip(src['panels'],dst['panels']):
            for k in ('id','title','type','gridPos','fieldConfig','options','description'):
                self.assertEqual(a.get(k),z.get(k),k)
            for t in z.get('targets',[]):
                self.assertEqual(t['datasource'],b.DS)
                self.assertIn('telemetry.',t['rawSql'])
                self.assertNotIn('influxdb',str(t))
                sql=p.render_sql(t['rawSql'],'2026-12-06T12:00:00Z','2026-12-06T12:10:00Z')
                self.assertNotIn('$__',sql)
                self.assertNotIn('now()',sql)
        self.assertFalse(dst['links'])

    def test_contract_drift(self):
        src=json.loads(b.ORIGINAL.read_text()); src['panels'][2]['targets'][0]['query']=src['panels'][2]['targets'][0]['query'].replace('load_w','grid_w')
        with self.assertRaises(ValueError): b.build(src)

    def test_empty_buckets_and_mismatch(self):
        lo=p.gate.ns('2026-12-06T12:00:00Z'); hi=lo+120*10**9
        a=[{'time':'2026-12-06T12:01:00+00:00','value':2.5},{'time':'2026-12-06T12:02:00+00:00','value':None}]
        f=[{'_time':'2026-12-06T12:01:00Z','_value':'2.5'}]
        self.assertTrue(p.compare(a,f,True,hi,lo)[0])
        z=copy.deepcopy(a); z[1]['value']=0
        self.assertFalse(p.compare(z,f,True,hi,lo)[0])
        self.assertFalse(p.compare(a[:1],f,True,hi,lo)[0])
        self.assertFalse(p.compare(a,[dict(f[0],_value='5')],True,hi,lo)[0])

    def test_latest_nanosecond_and_value(self):
        a=[{'time':'2026-12-06T12:00:00.123456+00:00','value':7}]
        f=[{'_time':'2026-12-06T12:00:00.123456789Z','_value':'7'}]
        self.assertTrue(p.compare(a,f,False,0,0)[0])
        self.assertFalse(p.compare(a,[],False,0,0)[0])
        self.assertFalse(p.compare(a,[dict(f[0],_value='8')],False,0,0)[0])

    def test_frozen_flux_imports(self):
        src=json.loads(b.ORIGINAL.read_text())['panels'][10]['targets'][0]['query']
        rendered=p.render_flux(src,'2026-12-06T12:00:00Z','2026-12-06T12:10:00Z')
        self.assertTrue(rendered.startswith('import "date"\nimport "timezone"\noption now ='))


if __name__=='__main__': unittest.main()
