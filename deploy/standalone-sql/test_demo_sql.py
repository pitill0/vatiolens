import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bootstrap import Stack, HERE
from demo_assets import SOURCES, PHYSICAL, META, generated, prepare
from demo_sql import payloads
from smoke import INV


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.here = Path(self.tmp.name)/'standalone-sql'
        self.here.mkdir()
        for name in ('compose.yaml','mosquitto.acl'):
            shutil.copyfile(HERE/name,self.here/name)
        target=self.here.parent/'grafana-sql';target.mkdir()
        shutil.copyfile(HERE/'../grafana-sql/energy.json',target/'energy.json')
        shutil.copyfile(HERE/'../grafana-sql/grid.json',target/'grid.json')
    def tearDown(self): self.tmp.cleanup()
    def test_project_boundary(self):
        for name, mode in [('vatiolens-sql',True),('vatiolens-demo-example',False)]:
            with self.assertRaises(RuntimeError): Stack(name,self.here,demo=mode)
        self.assertIn(str(self.here/'.demo-compose.yaml'),Stack('vatiolens-demo-example',self.here,demo=True).c)
        self.assertIn(str(self.here/'compose.yaml'),Stack('vatiolens-sql',self.here).c)
    def test_acl_and_compose(self):
        data=generated(self.here)
        self.assertEqual(len(data),4)
        grid=json.loads(data[self.here/'.demo/grid.json'])
        self.assertIn('DEMO',grid['title'])
        self.assertTrue(all("'demo-grid-01'" in t['rawSql'] and "'grid-meter-01'" not in t['rawSql'] for p in grid['panels'] for t in p['targets']))
        acl=data[self.here/'.demo/mosquitto.acl']
        for source in SOURCES.values(): self.assertEqual(acl.count(source),2)
        self.assertNotIn('grid-meter-01',acl)
        self.assertNotIn('/v1/inverter-01/',acl)
        compose=data[self.here/'.demo-compose.yaml']
        self.assertEqual(compose.count('127.0.0.1:${'),3)
        self.assertIn('./.demo/energy.json:',compose)
        self.assertIn('./.demo/mosquitto.acl:',compose)
    def test_dashboard(self):
        d=json.loads(generated(self.here)[self.here/'.demo/energy.json'])
        self.assertIn('DEMO',d['title']);self.assertIn('synthetic',d['tags'])
        count=0
        for p in d['panels']:
            for t in p.get('targets',[]):
                sql=t['rawSql'];count+=1
                self.assertEqual(sum(sql.count("'"+source+"'") for source in SOURCES.values()),1)
                self.assertFalse(any("'"+source+"'" in sql for source in PHYSICAL.values()))
                if p['id'] in META:
                    _,new,label=META[p['id']];self.assertIn("'"+new+"'",sql)
                    self.assertEqual(p['fieldConfig']['defaults']['mappings'][0]['options']['1']['text'],label)
        self.assertEqual(count,35)
    def test_assets_restrictive_umask_and_idempotence(self):
        before=(self.here/'compose.yaml').read_bytes()
        old=os.umask(0o077)
        try:prepare(self.here);prepare(self.here)
        finally:os.umask(old)
        for path in generated(self.here): self.assertEqual(path.stat().st_mode & 0o777,0o644)
        self.assertEqual((self.here/'compose.yaml').read_bytes(),before)
    def test_refuse_modified_assets(self):
        prepare(self.here);p=self.here/'.demo/mosquitto.acl';p.write_text('other')
        with self.assertRaises(RuntimeError):prepare(self.here)
        self.assertEqual(p.read_text(),'other')
    def test_refuse_wrong_workspace(self):
        (self.here/'.project').write_text('vatiolens-sql\n')
        stack=Stack('vatiolens-demo-example',self.here,demo=True)
        with patch.object(stack,'own'):
            with self.assertRaisesRegex(RuntimeError,'workspace project mismatch'): stack.prepare()
        self.assertFalse((self.here/'.demo').exists())
    def test_model_payload_contract(self):
        model=[dict(second=i,solar_w=1000.,load_w=600.,battery_w=100.,grid_w=-300.,soc_wh=5000.) for i in range(5)]
        end=1760000000123456789
        with patch('demo_sql.WARMUP',2):
            result=payloads(model,2,2,end,'sunny',42)
            self.assertEqual(result,payloads(model,2,2,end,'sunny',42))
        self.assertEqual(len(result),4)
        self.assertEqual(result[0][1]['negative_energy_estimate_wh'],300/3600)
        self.assertEqual(result[3][1]['source_id'],SOURCES['inverter'])
        self.assertEqual(set(result[3][1]['values']),set(INV))
        self.assertAlmostEqual(result[3][1]['values']['pv_daily_kwh'],5000/3600000)
        self.assertEqual(result[3][1]['model_second'],4)
        self.assertTrue(result[3][1]['timestamp_utc'].endswith('.123456789Z'))
        self.assertNotEqual(result[0][1]['message_id'],result[2][1]['message_id'])
        self.assertEqual(result[2][1]['quality'],'synthetic')
        self.assertEqual(result[2][1]['coverage_s'],1)
    def test_invalid_frame(self):
        f=dict(second=0,solar_w=1000.,load_w=600.,battery_w=100.,grid_w=99.,soc_wh=5000.)
        with patch('demo_sql.WARMUP',0):
            with self.assertRaisesRegex(RuntimeError,'energy balance'):payloads([f],1,1,1760000000000000000,'sunny',42)
            with self.assertRaisesRegex(RuntimeError,'incomplete'):payloads([],1,1,1760000000000000000,'sunny',42)


if __name__=='__main__':unittest.main()
