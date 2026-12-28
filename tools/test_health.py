"""Deterministic health contract tests, no infrastructure required."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'deploy/timescaledb/lifecycle'))
import health as h

class Health(unittest.TestCase):
    def baseline(self):
        return dict(database='PASS', disk='PASS', backup='PASS', oss='NOT_CONFIGURED',
                    jobs='NOT_CONFIGURED', archives='NOT_CONFIGURED', grid_telemetry='PASS',
                    inverter_telemetry='PASS', grid_telemetry_continuity='PASS',
                    inverter_telemetry_continuity='PASS')
    def test_matrix(self):
        for changes, expected in [({},'HEALTHY'), ({'inverter_telemetry':'FAIL'},'DEGRADED'),
                ({'grid_telemetry':'FAIL'},'DEGRADED'), ({'grid_telemetry':'FAIL','inverter_telemetry':'FAIL'},'UNHEALTHY'),
                ({'grid_telemetry_continuity':'WARN'},'DEGRADED'), ({'database':'FAIL'},'UNHEALTHY'),
                ({'disk':'FAIL'},'UNHEALTHY'), ({'backup':'FAIL'},'DEGRADED'),
                ({'archives':'WARN'},'DEGRADED'), ({'jobs':'FAIL'},'DEGRADED'),
                ({'oss':'FAIL'},'DEGRADED'), ({'disk':'invalid'},'UNKNOWN')]:
            with self.subTest(changes=changes):
                self.assertEqual(h.evaluate(self.baseline() | changes)['status'],expected)
    def test_unknown_precedence(self):
        checks=self.baseline() | {'database':'FAIL','inverter_telemetry':'FAIL'}
        self.assertEqual(h.evaluate(checks,unknown=['database'])['status'],'UNKNOWN')
        result=h.evaluate(checks,unknown=['inverter_telemetry'])
        self.assertEqual(result['status'],'UNHEALTHY'); self.assertEqual(len(result['reasons']),2)
    def test_missing_and_required(self):
        checks=self.baseline(); del checks['oss']
        self.assertEqual(h.evaluate(checks)['status'],'UNKNOWN')
        self.assertEqual(h.evaluate(self.baseline(),require_oss=True)['status'],'DEGRADED')
        self.assertEqual(h.evaluate(self.baseline(),archive_configured=True)['status'],'DEGRADED')
    def test_sources(self):
        result=h.evaluate(self.baseline() | {'inverter_telemetry':'FAIL'})
        self.assertEqual(result['core'],'HEALTHY')
        self.assertEqual(result['sources']['inverter']['freshness'],'UNHEALTHY')
        self.assertEqual(result['sources']['grid']['freshness'],'HEALTHY')
        self.assertEqual(result['sources']['inverter']['recovery'],'UNKNOWN')
    def test_supervised(self):
        checks=self.baseline() | {'backup_scheduler':'FAIL','service_1':'PASS'}
        result=h.evaluate(checks,supervised=True,services=['ingestor'])
        self.assertEqual(result['status'],'DEGRADED'); self.assertEqual(result['recoverability'],'DEGRADED')
        self.assertEqual(result['services'],{'service_1':'ingestor'})
        self.assertEqual(h.evaluate(checks | {'service_1':'FAIL'},supervised=True,services=['ingestor'])['status'],'UNHEALTHY')
    def test_wrapper_failure(self):
        self.assertEqual(h.evaluate({'monitor':'FAIL'},supervised=True)['status'],'UNKNOWN')

if __name__=='__main__': unittest.main()
