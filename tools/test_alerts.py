"""Deterministic operational alert policy tests, no network or production."""
import contextlib
import copy
import datetime as dt
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'deploy/timescaledb/lifecycle'))
import alerts as a

SERVICES = ('svc-vatiolens-ingestor', 'svc-postgrest')
BASE = 1798660000


def report(t=0, grid=15, inverter=16, core=True, recovery='HEALTHY'):
    def freshness(x, limit):
        return 'HEALTHY' if x is not None and type(x) in (int, float) and -5 <= x <= limit else 'UNHEALTHY'
    return {'at': dt.datetime.fromtimestamp(BASE+t, dt.timezone.utc).isoformat(),
            'healthy': core and grid is not None and inverter is not None and grid <= 30 and inverter <= 120 and recovery == 'HEALTHY',
            'checks': {}, 'metrics': {'grid_telemetry': {'age_s': grid}, 'inverter_telemetry': {'age_s': inverter}},
            'health': {'version': 1, 'core': 'HEALTHY', 'checks': {'database': 'HEALTHY' if core else 'UNHEALTHY', 'disk': 'HEALTHY', 'service_1': 'HEALTHY', 'service_2': 'HEALTHY'},
                       'services': {'service_1': SERVICES[0], 'service_2': SERVICES[1]},
                       'sources': {'grid': {'freshness': freshness(grid, 30), 'continuity': 'DEGRADED'}, 'inverter': {'freshness': freshness(inverter, 120), 'continuity': 'DEGRADED'}},
                       'recoverability': recovery}}


class Policy(unittest.TestCase):
    def step(self, r, state=None):
        return a.decide(r, a.initial_state() if state is None else state, SERVICES)

    def test_normal_and_continuity(self):
        self.assertEqual(self.step(report())[0], dict.fromkeys(a.SCOPES, True))

    def test_grid_threshold_and_recovery(self):
        v, s = self.step(report(grid=120)); self.assertTrue(v['grid'])
        v, s = self.step(report(grid=120.01), s); self.assertFalse(v['grid'])
        v, s = self.step(report(grid=90), s); self.assertFalse(v['grid'])
        v, s = self.step(report(grid=30), s); self.assertTrue(v['grid'])

    def test_inverter_threshold_and_recovery(self):
        for age in (121, 180, 300, 600):
            self.assertTrue(self.step(report(inverter=age))[0]['inverter'])
        v, s = self.step(report(inverter=600.01)); self.assertFalse(v['inverter'])
        self.assertTrue(v['core'] and v['grid'])
        v, s = self.step(report(inverter=599), s); self.assertFalse(v['inverter'])
        v, s = self.step(report(inverter=120), s); self.assertTrue(v['inverter'])

    def test_both_diagnostic_stale_not_core(self):
        r = report(grid=45, inverter=300); r['health']['core'] = 'UNHEALTHY'
        self.assertEqual(self.step(r)[0], dict.fromkeys(a.SCOPES, True))

    def test_core_failure_and_missing_service(self):
        v, _ = self.step(report(core=False)); self.assertFalse(v['core'])
        self.assertTrue(v['grid'] and v['inverter'])
        r = report(); del r['health']['checks']['service_1']; self.assertFalse(self.step(r)[0]['core'])
        r = report(); r['checks']['monitor'] = 'FAIL'; self.assertFalse(self.step(r)[0]['core'])
        r = report(); r['health']['checks']['database'] = 'UNKNOWN'; self.assertFalse(self.step(r)[0]['core'])

    def test_unknown_and_missing_samples(self):
        r = report(inverter=None); self.assertFalse(self.step(r)[0]['inverter'])
        r['health']['sources']['inverter']['freshness'] = 'UNKNOWN'
        self.assertIsNone(self.step(r)[0]['inverter'])
        r = report(); del r['metrics']['inverter_telemetry']; self.assertIsNone(self.step(r)[0]['inverter'])
        for age in (-5.01, float('nan'), float('inf')):
            self.assertIsNone(self.step(report(inverter=age))[0]['inverter'])
        r = report(recovery='UNKNOWN'); self.assertIsNone(self.step(r)[0]['recoverability'])

    def test_recoverability_persistence_and_clear(self):
        s = a.initial_state()
        for t in range(0, 900, 60):
            v, s = self.step(report(t, recovery='DEGRADED'), s); self.assertTrue(v['recoverability'])
        v, s = self.step(report(899, recovery='DEGRADED'), s); self.assertTrue(v['recoverability'])
        v, s = self.step(report(900, recovery='DEGRADED'), s); self.assertFalse(v['recoverability'])
        v, s = self.step(report(960, recovery='UNKNOWN'), s); self.assertIsNone(v['recoverability'])
        v, s = self.step(report(1020, recovery='DEGRADED'), s); self.assertFalse(v['recoverability'])
        v, s = self.step(report(1080), s); self.assertTrue(v['recoverability'])
        self.assertFalse(s['recovery']['latched'])

    def test_recoverability_gap_and_clock_reversal(self):
        v, s = self.step(report(0, recovery='DEGRADED'))
        v, s = self.step(report(180, recovery='DEGRADED'), s)
        self.assertEqual(s['recovery']['since'], BASE)
        v, s = self.step(report(361, recovery='DEGRADED'), s)
        self.assertEqual(s['recovery']['since'], BASE+361)
        v, s = self.step(report(10, recovery='DEGRADED'), s)
        self.assertEqual(s['recovery']['since'], BASE+10)
        self.assertTrue(v['recoverability'])

    def test_source_unknown_does_not_clear_latched(self):
        _, s = self.step(report(inverter=601))
        r = report(inverter=300); r['health']['sources']['inverter']['freshness'] = 'UNKNOWN'
        v, s = self.step(r, s); self.assertIsNone(v['inverter'])
        self.assertFalse(self.step(report(inverter=300), s)[0]['inverter'])

    def test_bad_state_rejected(self):
        with self.assertRaises(RuntimeError): self.step(report(), {'version': 1})

    def test_normalize_ui_query(self):
        validate = lambda v, allow: v
        base = 'https://kuma.example/api/push/abc'
        self.assertEqual(a.normalize(base+'?status=up&msg=OK&ping=', validate, False), base)
        with self.assertRaises(RuntimeError): a.normalize(base+'?status=down', validate, False)


class Delivery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(); self.path = self.root/'kuma-scoped'
        self.path.mkdir(mode=0o700)
        self.write(self.path/'state.json', a.initial_state())
        (self.path/'legacy-active').write_text('legacy')
        self.calls = []

    @staticmethod
    def write(path, value): path.write_text(json.dumps(value))
    @staticmethod
    def read(path): return path.read_text()

    def push(self, path, status, allow_http=False): self.calls.append((path.name, status, allow_http))

    def deliver(self, r, push=None):
        with contextlib.redirect_stdout(io.StringIO()):
            a.deliver(self.root, r, SERVICES, push or self.push, self.read, self.write)
        return json.loads(self.read(self.path/'status.json'))

    def test_shadow_then_cutover(self):
        r = report(inverter=300)
        result = self.deliver(r)
        self.assertEqual(len(self.calls), 5)
        self.assertIn(('kuma.url', False, False), self.calls)
        self.assertIn(('inverter.url', True, False), self.calls)
        with patch.object(a, 'recent_ack', return_value=result), contextlib.redirect_stdout(io.StringIO()):
            a.cutover(self.root, self.read)
        self.calls.clear(); result = self.deliver(r)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(result['legacy'], 'DISABLED')

    def test_failure_isolated_and_secret_not_logged(self):
        def fail(path, status, allow_http=False):
            self.push(path, status, allow_http)
            if path.name == 'grid.url': raise RuntimeError('secret token')
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream), self.assertRaises(RuntimeError):
            a.deliver(self.root, report(), SERVICES, fail, self.read, self.write)
        self.assertEqual(len(self.calls), 5)
        self.assertNotIn('secret token', stream.getvalue())
        self.assertEqual(json.loads(self.read(self.path/'status.json'))['scopes']['grid']['delivery'], 'FAILED')

    def test_unknown_withholds(self):
        r = report(); r['health']['sources']['grid']['freshness'] = 'UNKNOWN'
        result = self.deliver(r)
        self.assertEqual(result['scopes']['grid'], {'alert':'UNKNOWN','delivery':'SKIPPED'})
        self.assertNotIn('grid.url', [v[0] for v in self.calls])

    def test_corrupt_state_does_not_emit_up(self):
        (self.path/'state.json').write_text('invalid')
        result = self.deliver(report())
        self.assertIn(('core.url', False, False), self.calls)
        self.assertEqual(result['scopes']['recoverability']['delivery'], 'SKIPPED')
        self.assertEqual((self.path/'state.json').read_text(), 'invalid')

    def test_ack_gate(self):
        self.deliver(report())
        self.assertEqual(a.recent_ack(self.root, self.read, BASE+149)['legacy'], 'ACK')
        with self.assertRaises(RuntimeError): a.recent_ack(self.root, self.read, BASE+150)
        r = report(); r['health']['sources']['grid']['freshness'] = 'UNKNOWN'; self.deliver(r)
        with self.assertRaises(RuntimeError): a.recent_ack(self.root, self.read, BASE+10)


if __name__ == '__main__': unittest.main()
