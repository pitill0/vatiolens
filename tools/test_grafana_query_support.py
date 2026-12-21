import unittest
from grafana_query_support import rows, NoRedirect, DASH_UID, DS_UID

class PortableGrafanaTests(unittest.TestCase):
    def test_numeric_rows(self):
        r={'frames':[{'schema':{'fields':[{'type':'number'}]},'data':{'values':[[1,None,2.5,True,float('nan')]]}}]}
        self.assertEqual(rows(r),[1,2.5])
    def test_failed_query(self):
        with self.assertRaises(RuntimeError):rows({'error':'internal'})
    def test_no_redirect(self):
        self.assertIsNone(NoRedirect().redirect_request(None,None,302,'found',{},'https://example.test/'))
    def test_ids(self):
        self.assertEqual(DASH_UID,'vatiolens-energy-sql-v1')
        self.assertEqual(DS_UID,'vatiolens-timescale-v1')
