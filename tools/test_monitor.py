#!/usr/bin/env python3
import datetime as dt
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'deploy/timescaledb/lifecycle'))
import monitor as m
import backup as b


class Monitor(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def bundle(self, age=0):
        path=self.root/'vatiolens-20261209T150000Z-test';path.mkdir(mode=0o700)
        f=path/'database.dump';f.write_bytes(b'PGDMP test');f.chmod(0o600)
        manifest={'format':1,'bytes':f.stat().st_size,'sha256':b.sha(f),'created_utc':(dt.datetime.now(m.UTC)-dt.timedelta(seconds=age)).isoformat()}
        p=path/'manifest.json';p.write_text(json.dumps(manifest));p.chmod(0o600)
        return path
    def test_freshness(self):
        for age in (None,float('nan'),float('inf'),-5.01,30.01,True):self.assertFalse(m.fresh(age,30))
        for age in (-5,0,30):self.assertTrue(m.fresh(age,30))
    def test_bounded_query(self):
        q=m.telemetry_sql(b.TABLES[0],'grid-meter-01');self.assertIn("interval '10 minutes'",q);self.assertIn('ORDER BY observed_at DESC LIMIT 1',q);self.assertIn('lag(observed_at)',q)
        with self.assertRaises(RuntimeError):m.telemetry_sql(b.TABLES[0],"x'; DROP TABLE x;")
        db=Mock();db.sql.return_value='{}';m.query(db,'SELECT 1');self.assertTrue(db.sql.call_args.args[0].startswith('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;'))
    def test_backup_age_and_hash(self):
        self.assertIsNone(m.latest_backup(self.root));path=self.bundle(3600)
        self.assertAlmostEqual(m.latest_backup(self.root)['age_s'],3600,delta=2);self.assertEqual(m.latest_backup(self.root,verify_hash=True)['integrity'],'sha256')
        (path/'database.dump').write_bytes(b'XGDMP test')
        self.assertEqual(m.latest_backup(self.root)['integrity'],'metadata-only')
        with self.assertRaises(RuntimeError):m.latest_backup(self.root,verify_hash=True)
    def test_backup_future_and_symlink(self):
        path=self.bundle(-60)
        with self.assertRaises(RuntimeError):m.latest_backup(self.root)
        (path/'database.dump').unlink();(path/'database.dump').symlink_to('/dev/null')
        with self.assertRaises(RuntimeError):m.latest_backup(self.root)
    def test_tick_restart_and_due(self):
        db=Mock();self.bundle(3600)
        with patch.object(b,'create') as create:
            self.assertFalse(m.backup_tick(db,self.root,interval_hours=24,minimum_free=0));create.assert_not_called()
            self.assertTrue(m.backup_tick(db,self.root,interval_hours=.5,minimum_free=0));create.assert_called_once_with(db,self.root)
    def test_tick_space_and_schedule(self):
        with patch.object(b,'create') as create:
            with self.assertRaises(RuntimeError):m.backup_tick(Mock(),self.root,minimum_free=2**63)
            create.assert_not_called()
        with patch.object(m,'backup_tick') as tick,patch.object(m.time,'sleep') as sleep:
            m.schedule(Mock(),self.root,24,0,1,3);self.assertEqual(tick.call_count,3);self.assertEqual(sleep.call_count,2)
    def test_fail_closed_and_optional(self):
        db=Mock();db.sql.side_effect=RuntimeError('sensitive raw data')
        result=m.collect(db,self.root,min_free=0)
        self.assertFalse(result['healthy']);self.assertEqual(result['checks']['database'],'FAIL');self.assertNotIn('sensitive',json.dumps(result))
        self.assertEqual(result['checks']['archives'],'NOT_CONFIGURED')
        self.assertEqual(result['health']['status'],'UNKNOWN')
        self.assertEqual(result['health']['sources']['inverter']['freshness'],'UNKNOWN')
    def test_real_http_push(self):
        received=[]
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                received.append(parse_qs(urlsplit(self.path).query));self.send_response(200);self.end_headers();self.wfile.write(b'{"ok":true}')
            def log_message(self,*args):pass
        server=HTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            secret=self.root/'push';secret.write_text(f'http://127.0.0.1:{server.server_port}/api/push/testToken');secret.chmod(0o600)
            with self.assertRaises(RuntimeError):m.push(secret,True)
            m.push(secret,True,True);m.push(secret,False,True)
            self.assertEqual([x['status'] for x in received],[['up'],['down']]);self.assertEqual(received[1]['msg'],['VatioLens health check failed'])
            secret.chmod(0o644)
            with self.assertRaises(RuntimeError):m.push(secret,True,True)
        finally:server.shutdown();server.server_close();thread.join()
    def test_redirect_rejected(self):
        self.assertIsNone(m.NoRedirect().redirect_request(None,None,302,None,None,'https://other.invalid'))
    def test_archives_inventory(self):
        self.assertEqual(m.archives(None,False),{'configured':False})
        self.assertEqual(m.archives(self.root,True)['bundles'],0)
        p=self.root/'grid_telemetry-2026-12-01-test';p.mkdir(mode=0o700)
        self.assertEqual(m.archives(self.root,False)['bundles'],1)
        with self.assertRaises(RuntimeError):m.archives(self.root,True)


if __name__=='__main__':os.umask(0o077);unittest.main()
