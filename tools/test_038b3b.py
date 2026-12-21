import copy
import json
import unittest
from build_grid_sql_dashboard import ORIGINAL, OUTPUT, build, FIELDS, UID
from arm64_native_gate import model, BINARIES
from pathlib import Path
from grid_sql_runtime import diagnostic_gate
from unittest.mock import patch
import io


class Tests(unittest.TestCase):
    def test_grid_generation(self):
        data=build(json.loads(ORIGINAL.read_text()))
        self.assertEqual(data,json.loads(OUTPUT.read_text()))
        self.assertEqual(data['uid'],UID)
        self.assertEqual(len(data['panels']),13)
        self.assertEqual(sum(len(x['targets']) for x in data['panels']),16)
        for p in data['panels']:
            for i,t in enumerate(p['targets']):
                sql=t['rawSql'];self.assertIn(FIELDS[p['id']][i],sql)
                self.assertIn("source_id = 'grid-meter-01'",sql)
                self.assertIn('observed_at >= ($__timeFrom())',sql)
                self.assertIn('observed_at < ($__timeTo())',sql)
                self.assertNotIn('influxdb',str(t))
    def test_drift_rejected(self):
        old=json.loads(ORIGINAL.read_text());old['panels'][0]['targets'][0]['query']+=' |> mean()'
        with self.assertRaises(ValueError):build(old)
    def test_age_and_energy(self):
        d=build(json.loads(ORIGINAL.read_text()))
        for pid in (6,7):self.assertIn('/1000.0',d['panels'][pid-1]['targets'][0]['rawSql'])
        self.assertIn('observed_ns',d['panels'][12]['targets'][0]['rawSql'])
        self.assertIn('count(power_mean_w)',d['panels'][11]['targets'][0]['rawSql'])
    def test_model(self):
        raw=b'\n'.join(json.dumps({'second':i}).encode() for i in range(12))
        self.assertEqual(len(model(raw)),64)
        with self.assertRaises(RuntimeError):model(raw.splitlines()[0])
    def test_diagnostics_runtime_fixture(self):
        data=json.loads(OUTPUT.read_text())
        sample=dict(timestamp_utc='2026-12-08T10:00:00.123456789Z',power_last_w=-2.,power_mean_w=-3.,power_min_w=-5.,power_max_w=1.,positive_energy_estimate_wh=20.,negative_energy_estimate_wh=10.,coverage_fraction=.9,sample_count=4,discontinuities=0)
        answers=iter([-2.,-3.,-5.,1.,-3.,-5.,1.,.02,.01,20.,10.,.9,4,0,1,2.])
        class API:
            def call(self,path,body=None):
                if body is None:return {'meta':{'provisioned':True},'dashboard':data}
                return {'results':{body['queries'][0]['refId']:{'frames':[{'schema':{'fields':[{'type':'number'}]},'data':{'values':[[next(answers)]]}}]}}}
        with patch('sys.stdout',new_callable=io.StringIO) as output:
            diagnostic_gate(API(),[sample],1,2)
        self.assertIn('GRID_SQL_RUNTIME_GATE=PASS targets=16',output.getvalue())
    def test_diagnostics_empty(self):
        class API:
            def call(self,*args):return {'meta':{'provisioned':True}}
        with self.assertRaisesRegex(RuntimeError,'no diagnostic fixture'):diagnostic_gate(API(),[],1,2)
    def test_external_contract(self):
        text=(Path(__file__).resolve().parents[1]/'deploy/external-sql/compose.yaml').read_text()
        self.assertEqual(text.count('external: true'),2)
        for s in ('ports:','volumes:','build:','privileged: true','depends_on:'):self.assertNotIn(s,text)
        self.assertIn('read_only: true',text);self.assertIn('cap_drop: [ALL]',text)
        self.assertEqual(len(BINARIES),3)

if __name__=='__main__':unittest.main()
