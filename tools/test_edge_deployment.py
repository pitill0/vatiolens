#!/usr/bin/env python3
"""Offline checks for the native/OCI boundary, not a runtime test."""
import configparser
from pathlib import Path
import unittest

EDGE=Path(__file__).resolve().parents[1]/'deploy/edge'

class EdgeDeployment(unittest.TestCase):
    def test_native_units(self):
        for kind in ('grid','inverter'):
            cfg=configparser.ConfigParser(interpolation=None)
            cfg.read(EDGE/'systemd'/('vatiolens-'+kind+'.service'))
            s=cfg['Service']; self.assertEqual(s['User'],'vatiolens-edge'); self.assertEqual(s['Group'],'vatiolens-edge')
            self.assertEqual(s['EnvironmentFile'],'/etc/vatiolens/'+kind+'.env')
            self.assertEqual(s['ExecStart'],'/usr/local/bin/vatiolens-'+kind+(' run' if kind=='grid' else ''))
            self.assertEqual(s['CapabilityBoundingSet'],''); self.assertEqual(s['NoNewPrivileges'],'true')
            self.assertEqual(s['Restart'],'on-failure'); self.assertEqual(s['TimeoutStopSec'],'60s')
            self.assertEqual(cfg['Unit']['StartLimitBurst'],'5')
            self.assertEqual(s.get('PrivateDevices','false'),'true' if kind=='inverter' else 'false')
    def test_oci_boundary(self):
        docker=(EDGE/'Dockerfile').read_text()
        for kind in ('grid','inverter'):
            self.assertIn('FROM scratch AS '+kind,docker)
            self.assertIn('ENTRYPOINT ["/usr/bin/vatiolens-'+kind+'"]',docker)
            compose=(EDGE/('compose.'+kind+'.yaml')).read_text()
            self.assertIn('read_only: true',compose);self.assertIn('cap_drop: [ALL]',compose)
            self.assertIn('user: "65532:65532"',compose);self.assertIn('env_file: ['+kind+'.env]',compose)
            self.assertNotIn('privileged:',compose)
        self.assertIn(':/dev/vatiolens:r', (EDGE/'compose.grid.yaml').read_text())
        self.assertNotIn('devices:',(EDGE/'compose.inverter.yaml').read_text())
    def test_example_secrets_empty(self):
        for kind in ('grid','inverter'):
            cfg=dict(line.split('=',1) for line in (EDGE/(kind+'.env.example')).read_text().splitlines())
            self.assertEqual(cfg['VATIOLENS_MQTT_PASSWORD'],'')
        self.assertIn('VATIOLENS_ACCEPT_CANDIDATE=no',(EDGE/'inverter.env.example').read_text())

    def test_optional_spool_writable_boundary(self):
        for kind in ('grid','inverter'):
            cfg=configparser.ConfigParser(interpolation=None)
            cfg.read(EDGE/'systemd'/('vatiolens-'+kind+'.service'))
            self.assertEqual(cfg['Service']['StateDirectory'],'vatiolens-'+kind)
            self.assertEqual(cfg['Service']['StateDirectoryMode'],'0700')
            overlay=(EDGE/('compose.'+kind+'.spool.yaml')).read_text()
            self.assertIn('create_host_path: false',overlay)
            self.assertIn('VATIOLENS_SPOOL_DIR: /var/lib/vatiolens-spool',overlay)
            self.assertIn(kind.upper()+'_SPOOL_PATH:',overlay)
            self.assertIn('VATIOLENS_SPOOL_DIR=\n',(EDGE/(kind+'.env.example')).read_text())
            self.assertIn('VATIOLENS_SPOOL_FORMAT=\n',(EDGE/(kind+'.env.example')).read_text())

if __name__=='__main__': unittest.main()
