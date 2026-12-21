#!/usr/bin/env python3
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'deploy/timescaledb/lifecycle'))
import monitor_identity as i
import monitor as m
import backup as b
import oss_rollups as oss

class MonitorIdentity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.key=self.root/'key';self.key.write_text('a'*64+'\n');self.key.chmod(0o600)
    def tearDown(self):self.tmp.cleanup()
    def test_password_file(self):
        self.assertEqual(i.password(self.key),'a'*64)
        self.key.chmod(0o644)
        with self.assertRaises(RuntimeError):i.password(self.key)
        self.key.chmod(0o600);self.key.write_text('a'*65+'\n')
        with self.assertRaises(RuntimeError):i.password(self.key)
        self.key.write_text('a'*64+'\n');link=self.root/'link';link.symlink_to(self.key)
        with self.assertRaises((RuntimeError,OSError)):i.password(link)
    def test_nonregular_and_parent_symlink(self):
        fifo=self.root/'fifo';os.mkfifo(fifo,0o600)
        with self.assertRaises(RuntimeError):i.private_text(fifo)
        folder=self.root/'folder';folder.mkdir();secret=folder/'secret';secret.write_text('x');secret.chmod(0o600)
        link=self.root/'folderlink';link.symlink_to(folder,target_is_directory=True)
        with self.assertRaises(RuntimeError):i.private_text(link/'secret')
    def test_no_secret_in_arguments(self):
        db=i.MonitorDB('test',self.root/'log',self.key,True)
        with patch.object(db,'run',return_value=b'answer\n') as run:
            self.assertEqual(db.sql('SELECT 1;'),'answer')
            args=run.call_args.args[0];self.assertEqual(args[:4],['exec','-i','test','sh'])
            self.assertNotIn('a'*64,' '.join(args));self.assertIn('-U vatiolens_monitor',args[-1]);self.assertIn('-h 127.0.0.1',args[-1]);self.assertEqual(run.call_args.kwargs['data'],b'a'*64+b'\nSELECT 1;\n')
        with self.assertRaises(RuntimeError):db.psql_args()
    def test_shell_stdin_contract(self):
        # Exercise the actual shell read/exec boundary with a fake psql which
        # does not expose the secret. No database or container required here.
        fake=self.root/'psql';fake.write_text('#!/bin/sh\n[ "$PGPASSWORD" = "'+('a'*64)+'" ] || exit 3\ncat\n');fake.chmod(0o700)
        result=sp.run(['sh','-c',i.LOGIN],input=b'a'*64+b'\nSELECT 1;\n',capture_output=True,env={**os.environ,'PATH':str(self.root)+':'+os.environ['PATH']},timeout=5)
        self.assertEqual(result.returncode,0);self.assertEqual(result.stdout,b'SELECT 1;\n');self.assertNotIn(b'a'*64,result.stderr)
    def test_role_contract(self):
        sql=i.role_sql('a'*64)
        for required in ('CREATE ROLE vatiolens_monitor LOGIN','NOINHERIT','CONNECTION LIMIT 4','scram-sha-256','default_transaction_read_only=on','SELECT (observed_at,source_id)','SELECT (version)','SELECT (bucket)','SELECT (day)','COMMIT;'):
            self.assertIn(required,sql)
        self.assertNotIn('GRANT SELECT ON telemetry.',sql);self.assertNotIn('pg_monitor TO',sql);self.assertNotIn('pg_read_all_data TO',sql)
        with self.assertRaises(RuntimeError):i.role_sql("x'; DROP ROLE postgres; --")
        self.assertIn('GRANT SELECT (bucket)',oss.init_sql());self.assertIn('vatiolens_monitor',b.ROLES)
    def test_restricted_mode_no_backup(self):
        with patch.object(sys,'argv',['monitor.py','backup-if-due','--container','test','--backup-dir',str(self.root),'--log-dir',str(self.root),'--sql-password-file',str(self.key)]),patch.object(m,'backup_tick') as tick:
            self.assertEqual(m.main(),1);tick.assert_not_called()
    def test_push_rejects_nonprivate_file_before_network(self):
        key=self.root/'push';key.write_text('https://localhost/api/push/token');key.chmod(0o644)
        with patch.object(m.request,'build_opener') as opener:
            with self.assertRaises(RuntimeError):m.push(key,True)
            opener.assert_not_called()

if __name__=='__main__':os.umask(0o077);unittest.main()
