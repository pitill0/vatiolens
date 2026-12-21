#!/usr/bin/env python3
import copy
import unittest
import grafana_sql_runtime as runtime


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.before={'name':'docker','networks':{'default':{'name':'docker_default'}},'services':{'grafana':{'networks':{'default':None},'image':'example'},'other':{'image':'unchanged'}}}
        self.after=copy.deepcopy(self.before)
        o=runtime.override_doc('grafana')
        self.after['networks'].update(o['networks'])
        self.after['services']['grafana']['networks'].update(o['services']['grafana']['networks'])

    def test_only_network(self):
        self.assertTrue(runtime.only_network_added(self.before,self.after,'grafana'))

    def test_other_service_change_denied(self):
        self.after['services']['other']['image']='changed'
        self.assertFalse(runtime.only_network_added(self.before,self.after,'grafana'))

    def test_explicit_existing_network(self):
        existing={"default":None}
        o=runtime.override_doc("grafana",existing)
        self.assertIn("default",o["services"]["grafana"]["networks"])
        self.assertEqual(existing,{"default":None})

    def test_gateway_change_denied(self):
        self.after['services']['grafana']['networks'][runtime.NET_KEY]['gw_priority']=10
        self.assertFalse(runtime.only_network_added(self.before,self.after,'grafana'))

    def test_unloaded_override_denied(self):
        self.assertFalse(runtime.only_network_added(self.before,self.before,'grafana'))

    def test_provisioned_source(self):
        d=runtime.provision_doc('test-only-password',1)['datasources'][0]
        self.assertEqual(d['uid'],runtime.DS_UID)
        self.assertEqual(d['user'],runtime.ROLE)
        self.assertFalse(d['isDefault']);self.assertFalse(d['editable'])
        self.assertTrue(d['jsonData']['timescaledb'])
        self.assertEqual(d['secureJsonData'],{'password':'test-only-password'})

    def test_numeric_rows(self):
        r={'frames':[{'schema':{'fields':[{'type':'time'},{'type':'number'}]},'data':{'values':[[1000,2000,3000,4000,5000],[1,None,2.5,True,float('nan')]]}}]}
        self.assertEqual(runtime.rows(r),[1,2.5])

    def test_failed_query(self):
        with self.assertRaises(RuntimeError):runtime.rows({'error':'internal'})


if __name__=='__main__':unittest.main()
