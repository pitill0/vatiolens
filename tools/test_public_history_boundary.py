import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import influx_history as history
import grafana_sql_runtime as grafana
import grafana_sql_parity as parity
import vatiolens_cutover as cutover

class PublicBoundaryTests(unittest.TestCase):
    def test_explicit_export_context(self):
        with patch.object(history.gate, 'query') as query:
            with self.assertRaises(TypeError):
                history.export(Path('/unused'), 1000)
            query.assert_not_called()
    def test_explicit_sql_engine_and_target(self):
        with patch.object(history.sp, 'run') as command:
            with self.assertRaises(TypeError):
                history.psql('db', 'SELECT 1;')
            with self.assertRaises(RuntimeError):
                history.psql('--invalid', 'SELECT 1;', engine=('docker',))
            with self.assertRaises(RuntimeError):
                history.psql('db', 'SELECT 1;', engine=())
            with self.assertRaises(RuntimeError):
                history.psql('db', 'SELECT 1;', engine='docker')
            with self.assertRaises(RuntimeError):
                history.psql('db', 'SELECT 1;', engine=('sh', '-c'))
            command.assert_not_called()
    def test_manifest_before_apply(self):
        with tempfile.TemporaryDirectory() as d, patch.object(history, 'psql') as sql:
            with self.assertRaises(FileNotFoundError):
                history.apply(Path(d),'db',True,engine=('docker',))
            sql.assert_not_called()
    def test_site_entrypoints_not_distributed(self):
        for module in (grafana, parity, cutover, history):
            self.assertFalse(hasattr(module, 'main'))
