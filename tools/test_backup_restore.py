#!/usr/bin/env python3
import hashlib
import json
import os
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch
from backup_validation_support import b, bounds, same_raw


class BackupTest(unittest.TestCase):
    def test_snapshot_import_first(self):
        s=b.snapshot_prefix('00000003-0000001B-1')
        self.assertLess(s.index('SET TRANSACTION SNAPSHOT'),s.index('SET LOCAL'))
        self.assertIn('READ ONLY',s)
        with self.assertRaises(RuntimeError):b.snapshot_prefix("bad'; DROP TABLE x;")

    def test_fingerprints_complete_and_stable(self):
        db=Mock()
        meta={'database':'vatiolens','pg_version':'170012','timescale':'2.32.2','edition':'timescale','schema':[1,2,3],'views':list(b.VIEWS)}
        line=json.dumps({'day':'2026-12-01T00:00:00+00:00','rows':2,'sha256':'a'*64})
        db.sql.side_effect=[json.dumps(meta)]+[line]*7
        m,groups=b.fingerprints(db,'00000003-0000001B-1')
        self.assertEqual(m,meta);self.assertEqual(len(groups),7)
        self.assertTrue(all(v==2 for v in b.totals(groups).values()))
        for call in db.sql.call_args_list:
            self.assertIn('SET TRANSACTION SNAPSHOT',call.args[0]);self.assertIn('ROLLBACK;',call.args[0])
        self.assertIn('ORDER BY observed_at,source_id,message_id',db.sql.call_args_list[1].args[0])
        self.assertIn('to_jsonb(t)',db.sql.call_args_list[1].args[0])

    def test_backup_manifest_and_tamper(self):
        with tempfile.TemporaryDirectory() as w:
            p=Path(w); data=p/'database.dump'; data.write_bytes(b'PGDMP test');data.chmod(0o600)
            m={'format':1,'bytes':data.stat().st_size,'sha256':hashlib.sha256(data.read_bytes()).hexdigest()}
            mf=p/'manifest.json';mf.write_text(json.dumps(m));mf.chmod(0o600)
            self.assertEqual(b.verify(p),m)
            data.write_bytes(b'PGDMP evil')
            with self.assertRaises(RuntimeError):b.verify(p)
            data.write_bytes(b'PGDMP test');data.chmod(0o644)
            with self.assertRaises(RuntimeError):b.verify(p)

    def test_private_dir(self):
        with tempfile.TemporaryDirectory() as w:
            p=Path(w); (p/'open').mkdir(mode=0o755);(p/'open').chmod(0o755)
            with self.assertRaises(RuntimeError):b.private_dir(p/'open')
            self.assertEqual(b.private_dir(p/'private'),p/'private')
            (p/'link').symlink_to(p/'private',target_is_directory=True)
            with self.assertRaises(RuntimeError):b.private_dir(p/'link')

    def test_bounds_and_parity(self):
        g={k:[{'day':'2026-10-25T00:00:00+00:00','rows':5,'sha256':'a'*64}] for k in b.TABLES}
        self.assertEqual(bounds(g),('2026-10-23','2026-10-28'))
        self.assertTrue(same_raw(g,g));z=json.loads(json.dumps(g));z[b.TABLES[0]][0]['sha256']='b'*64
        self.assertFalse(same_raw(z,g))

    def test_reject_unknown_schema(self):
        db=Mock();db.sql.return_value=json.dumps({'database':'vatiolens','pg_version':'170012','timescale':'2.32.2','edition':'apache','schema':[1,2],'views':[]})
        with self.assertRaises(RuntimeError):b.fingerprints(db)
        self.assertEqual(db.sql.call_count,1)

    def test_create_and_failure_publication(self):
        meta={'database':'vatiolens','pg_version':'170012','timescale':'2.32.2','edition':'apache','schema':[1,2,3],'views':[]}
        groups={t:[{'day':'2026-12-01T00:00:00+00:00','rows':2,'sha256':'a'*64}] for t in b.TABLES}
        real_popen=subprocess.Popen
        def holder(*args,**kwargs):
            return real_popen([sys.executable,'-u','-c',"import sys; sys.stdin.readline(); print('00000003-0000001B-1',flush=True); sys.stdin.read()"],**kwargs)
        with tempfile.TemporaryDirectory() as w:
            out=Path(w);db=Mock();db.log=out/'private.log';db.d=[];db.psql_args.return_value=[]
            db.identity.return_value={'Id':'a'*64,'Image':'sha256:'+'b'*64,'State':{'StartedAt':'time'},'RestartCount':0,'Config':{'Image':'fixture'}}
            def exec_ok(*args,**kw):
                if args[0]=='pg_dump':
                    self.assertIn('--snapshot=00000003-0000001B-1',args);kw['outfile'].write(b'PGDMP test')
                else:return b'grid_telemetry inverter_telemetry'
            db.exec.side_effect=exec_ok
            with patch.object(b.sp,'Popen',side_effect=holder),patch.object(b,'fingerprints',return_value=(meta,groups)) as f:
                final,m=b.create(db,out);self.assertEqual(b.verify(final),m)
                f.assert_called_once_with(db,'00000003-0000001B-1')
                self.assertEqual(len(list(out.glob('vatiolens-*'))),1)
                db.exec.side_effect=RuntimeError('simulated dump failure')
                with self.assertRaises(RuntimeError):b.create(db,out)
                self.assertEqual(len(list(out.glob('vatiolens-*'))),1)
                self.assertFalse(list(out.glob('.incomplete-*')))


if __name__=='__main__':
    os.umask(0o077)
    unittest.main()
