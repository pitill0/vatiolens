#!/usr/bin/env python3
import datetime as dt
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from lifecycle_sql import LIFECYCLE
sys.path.insert(0,str(LIFECYCLE))
import operations as o


class OperationsTests(unittest.TestCase):
    def test_reference_layout(self):
        self.assertEqual(o.layout(o.STATE,'svc-timescaledb')[0],'vatiolens-ops')
        for state,container in [(Path('/tmp/other'),'svc-timescaledb'),(o.STATE,'postgres')]:
            with self.assertRaises(RuntimeError):o.layout(state,container)

    def test_test_layout_requires_exact_container(self):
        project='vatiolens-test-038d1b1-abc'
        state=Path('/var/lib')/project
        self.assertEqual(o.layout(state,project+'-timescaledb-1',project)[1],o.TEST_UNIT_DIR)
        with self.assertRaises(RuntimeError):o.layout(state,'svc-timescaledb',project)
        with self.assertRaises(RuntimeError):o.layout(state,project+'-timescaledb-1','evil')

    def test_service_separates_modes(self):
        check=o.unit_text(o.STATE,'svc-timescaledb','vatiolens-ops','check')
        backup=o.unit_text(o.STATE,'svc-timescaledb','vatiolens-ops','backup')
        for value in (check,backup):
            for line in ('User=root','UMask=0077','ProtectSystem=strict','ProtectHome=yes','PrivateTmp=yes','NoNewPrivileges=yes','ReadWritePaths=/var/lib/vatiolens-ops'):
                self.assertIn(line,value)
            self.assertNotIn('sudo',value);self.assertNotIn('/home/',value)
        self.assertIn(' run check ',check);self.assertIn(' run backup ',backup)
        self.assertIn('TimeoutStartSec=90s',check);self.assertIn('TimeoutStartSec=30min',backup)

    def test_timer_intervals(self):
        self.assertIn('OnUnitInactiveSec=1min',o.timer_text('vatiolens-ops','check'))
        self.assertIn('OnUnitInactiveSec=1h',o.timer_text('vatiolens-ops','backup'))
        self.assertIn('OnActiveSec=3s',o.timer_text('test','check',True))

    def test_status_freshness_and_failure(self):
        now=dt.datetime.now(dt.timezone.utc)
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'status.json';self.assertFalse(o.status_healthy(f,now))
            for hours,ok,expected in [(1,True,True),(3,True,False),(1,False,False),(-1,True,False)]:
                o.json_write(f,{'ok':ok,'at':(now-dt.timedelta(hours=hours)).isoformat()})
                self.assertEqual(o.status_healthy(f,now),expected)
                self.assertEqual(f.stat().st_mode&0o777,0o600)
            f.chmod(0o644);self.assertFalse(o.status_healthy(f,now))

    def test_kuma_url_validation(self):
        valid='https://kuma.example/api/push/abc_123'
        self.assertEqual(o.kuma_url(valid),valid)
        self.assertEqual(o.kuma_url(valid.replace('https','http'),True),valid.replace('https','http'))
        for value in (valid.replace('https','http'),valid+'?status=up',valid+'#x',valid.replace('kuma.example','user@kuma.example'),'https://kuma.example/other','https://kuma.example/api/push/abc\n'):
            with self.assertRaises((RuntimeError,ValueError)):o.kuma_url(value)

    def test_atomic_file_replaces_symlink_not_target(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);target=base/'target';target.write_text('safe');link=base/'link';link.symlink_to(target)
            o.write_atomic(link,b'new');self.assertEqual(target.read_text(),'safe');self.assertFalse(link.is_symlink());self.assertEqual(link.read_bytes(),b'new')

    def test_shadow_scheduler_and_legacy_delivery(self):
        from test_health import Health
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'kuma.url').touch()
            checks=Health().baseline()
            report={'healthy':True,'checks':checks,'metrics':{}}
            with patch.object(o,'require_root'), patch.object(o,'layout',return_value=('x',o.UNIT_DIR,())), patch.object(o,'safe_root',side_effect=lambda p:p), patch.object(o.identity,'MonitorDB'), patch.object(o.m,'collect',return_value=report), patch.object(o,'status_healthy',return_value=False), patch.object(o.m,'push') as push:
                self.assertEqual(o.run(root,'test','check'),1)
                push.assert_called_once_with(root/'kuma.url',False,allow_http=False)
                saved=json.loads((root/'last-check.json').read_text())
                self.assertEqual(saved['health']['status'],'DEGRADED')
                self.assertFalse(saved['healthy'])
        self.assertIn('health.py',o.FILES)

    def test_shadow_exception_after_healthy_collect_fails_closed(self):
        from test_health import Health
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'kuma.url').touch()
            checks=Health().baseline()
            report={'healthy':True,'checks':checks,'metrics':{},
                    'health':o.h.evaluate(checks)}
            with patch.object(o,'require_root'), patch.object(o,'layout',return_value=('x',o.UNIT_DIR,())), patch.object(o,'safe_root',side_effect=lambda p:p), patch.object(o.identity,'MonitorDB'), patch.object(o.m,'collect',return_value=report), patch.object(o,'status_healthy',side_effect=OverflowError('PRIVATE_SENTINEL')), patch.object(o.m,'push') as push:
                self.assertEqual(o.run(root,'test','check'),1)
                push.assert_called_once_with(root/'kuma.url',False,allow_http=False)
                saved=json.loads((root/'last-check.json').read_text())
                self.assertFalse(saved['healthy'])
                self.assertEqual(saved['checks']['monitor'],'FAIL')
                self.assertEqual(saved['health']['status'],'UNKNOWN')
                self.assertEqual(saved['metrics']['monitor_error'],'OverflowError')
                self.assertNotIn('PRIVATE_SENTINEL',json.dumps(saved))

    def test_scoped_delivery_preserves_health_and_exit(self):
        from test_health import Health
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'kuma.url').touch(); (root/'kuma-scoped').mkdir()
            checks=Health().baseline() | {'inverter_telemetry':'FAIL'}
            report={'healthy':False,'checks':checks,'metrics':{}}
            with patch.object(o,'require_root'), patch.object(o,'layout',return_value=('x',o.UNIT_DIR,())), patch.object(o,'safe_root',side_effect=lambda p:p), patch.object(o.identity,'MonitorDB'), patch.object(o.m,'collect',return_value=report), patch.object(o,'status_healthy',return_value=True), patch.object(o.m,'push') as push, patch.object(o.alerts,'deliver') as deliver:
                self.assertEqual(o.run(root,'test','check'),1)
                push.assert_not_called()
                deliver.assert_called_once_with(root,report,(),push,o.identity.private_text,o.json_write)
                saved=json.loads((root/'last-check.json').read_text())
                self.assertEqual(saved['health']['status'],'DEGRADED')
                self.assertFalse(saved['healthy'])
        self.assertIn('alerts.py',o.FILES)

    def test_no_existing_state_install(self):
        with patch.object(o,'require_root'),patch.object(o,'layout',return_value=('x',o.UNIT_DIR,())):
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaisesRegex(RuntimeError,'existing state'):o.install(Path(d),'ignored')

if __name__=='__main__':unittest.main()
