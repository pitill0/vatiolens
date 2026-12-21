import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import vatiolens_cutover as c

class CutoverTests(unittest.TestCase):
    def setUp(self):
        self.raw=(c.ROOT/'deploy/standalone/telegraf.conf').read_bytes()
    def test_exclusive(self):
        self.assertTrue(c.exclusive_config(self.raw))
        for raw in (self.raw+b'\n[[inputs.cpu]]\n',self.raw.replace(b'bucket = "vatiolens"',b'bucket = "other"'),self.raw.replace(b'vatiolens/v1/+/grid/telemetry',b'#'),self.raw.replace(b'vatiolens/v1/+/grid/telemetry',b'vatiolens/v1/other/grid/telemetry')):
            with self.assertRaises(RuntimeError):c.exclusive_config(raw)
    def test_argv(self):
        self.assertTrue(c.allowed_argv(['/usr/bin/telegraf','--config',c.CONF_IN,'--config-directory=/etc/telegraf/telegraf.d']))
        self.assertFalse(c.allowed_argv(['telegraf','--config','https://example.test/config']))
        self.assertFalse(c.allowed_argv(['sh','-c','telegraf']))
    def test_profile(self):
        old={'services':{'grafana':{'networks':{'sql':{}}}},'networks':{'sql':{'external':True}}}
        new=c.profile_override(old,'telegraf');self.assertNotIn('telegraf',old['services'])
        self.assertEqual(new['services']['telegraf'],{'profiles':[c.PROFILE],'restart':'no'})
        base={'services':{'grafana':{},'telegraf':{'restart':'unless-stopped'}},'networks':{}}
        after=copy.deepcopy(base);after['services']['telegraf'].update(new['services']['telegraf'])
        self.assertTrue(c.profile_only(base,after,'telegraf'));after['services']['grafana']['restart']='no';self.assertFalse(c.profile_only(base,after,'telegraf'))
    def test_prefix(self):
        values={t:{'first_ns':1,'last_ns':2,'points':2} for t in c.h.TABLES}
        prev={'sources':copy.deepcopy(values)};self.assertTrue(c.prefix_matches(prev,values));values['grid_telemetry']['points']=3;self.assertFalse(c.prefix_matches(prev,values))
    def test_export_lower(self):
        with patch.object(c.h.gate,'query',return_value=[]) as q:
            with self.assertRaises(RuntimeError):c.h.export(Path('/unused'),1000,lower=100,ctx=('https://example.invalid/api/v2/query','fixture-token'))
            self.assertIn(c.h.stamp(100),q.call_args_list[0].args[1])
    def test_primary_title(self):
        obj=json.loads((c.ROOT/'deploy/grafana-sql/energy.json').read_text());self.assertEqual(obj['uid'],c.r.DASH_UID);self.assertNotIn('candidate',obj['title']);self.assertEqual(sum(len(x.get('targets',[])) for x in obj['panels']),35)

if __name__=='__main__':unittest.main()
