#!/usr/bin/env python3
import datetime as dt
import gzip
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

import retention_validation_support as gate
from lifecycle_sql import definitions
import oss_rollups as oss
import archive as a
import backup as b


class RetentionTest(unittest.TestCase):
    def test_calendar_boundaries(self):
        for day,hours in ((dt.date(2026,3,29),23),(dt.date(2026,10,25),25),(dt.date(2026,12,1),24)):
            lo,hi=map(dt.datetime.fromisoformat,oss.bounds(day))
            self.assertEqual((hi-lo).total_seconds(),hours*3600)
        with self.assertRaises(RuntimeError):oss.bounds('2026-03-29')

    def test_canonical_queries(self):
        self.assertEqual(oss.definitions(),definitions())
        day=dt.date(2026,3,29)
        for name,q in definitions().items():
            self.assertEqual(oss.query(name,day).replace('\nWHERE '+oss.predicate(day),''),q)
        sql=oss.init_sql();self.assertNotIn('timescaledb.continuous',sql);self.assertEqual(sql.count('WITH NO DATA'),5)
        self.assertIn("IS DISTINCT FROM 'apache'",sql)

    def test_refresh_guard_and_atomicity(self):
        sql=oss.refresh_sql(dt.date(2020,1,1))
        self.assertIn('REPEATABLE READ',sql);self.assertIn('pg_advisory_xact_lock',sql)
        self.assertLess(sql.index('sealed archive day'),sql.index('DELETE FROM'))
        self.assertEqual(sql.count('DELETE FROM analytics_oss.'),5)
        self.assertEqual(sql.count('INSERT INTO analytics_oss.'),5)
        self.assertNotIn('DELETE FROM telemetry',sql);self.assertTrue(sql.endswith('COMMIT;'))
        with self.assertRaises(RuntimeError):oss.refresh_sql(dt.datetime.now(oss.TZ).date())

    def test_archive_manifest_tamper(self):
        with tempfile.TemporaryDirectory() as w:
            p=Path(w);z=p/'rows.csv.gz'
            with gzip.open(z,'wb') as f:f.write(b'observed_at,payload\n2026-01-01,"line\nline"\n')
            z.chmod(0o600);data=a.stats(z);self.assertEqual(data['rows'],1)
            m={'format':1,'schema':[1,2,3],'table':'grid_telemetry','day':'2026-01-01','timezone':'Europe/Madrid','data':data}
            mf=p/'manifest.json';mf.write_text(json.dumps(m));mf.chmod(0o600)
            self.assertEqual(a.verify(p),m)
            with gzip.open(z,'wb') as f:f.write(b'observed_at,payload\n2026-01-01,altered\n')
            with self.assertRaises(RuntimeError):a.verify(p)

    def test_archive_shape_and_permissions(self):
        with tempfile.TemporaryDirectory() as w:
            z=Path(w)/'rows.csv.gz'
            with gzip.open(z,'wb') as f:f.write(b'field,field\n1,2\n')
            with self.assertRaises(RuntimeError):a.stats(z)
            with gzip.open(z,'wb') as f:f.write(b'field,other\n1\n')
            with self.assertRaises(RuntimeError):a.stats(z)


    def test_archive_verify_never_writes_telemetry(self):
        cols=['observed_at','source_id','message_id','payload']
        pre,post=gate.archive_sql('grid_telemetry',cols,dt.date(2026,1,1),3,True)
        self.assertIn('WITH NO DATA',pre);self.assertIn('ADD PRIMARY KEY',pre)
        self.assertNotIn('INCLUDING INDEXES',pre);self.assertNotIn('LOCK TABLE',pre)
        self.assertNotIn('INSERT INTO telemetry',post);self.assertIn('archive restore mismatch',post)
        self.assertTrue(post.endswith('ROLLBACK;\n'))

    def test_archive_restore_only_inserts_missing_rows(self):
        pre,post=gate.archive_sql('grid_telemetry',['observed_at','source_id','message_id'],dt.date(2026,1,1),3)
        self.assertIn('LOCK TABLE ONLY telemetry.grid_telemetry',pre)
        self.assertIn('WHERE t.observed_at IS NULL',post);self.assertIn('ON CONFLICT',post)
        self.assertLess(post.index('archive key collision'),post.index('INSERT INTO'))
        self.assertLess(post.index('INSERT INTO'),post.index('archive restore mismatch'))
        self.assertTrue(post.endswith('COMMIT;\n'))
        with self.assertRaises(RuntimeError):gate.archive_sql('evil',['observed_at'],dt.date(2026,1,1),3)

    def test_archive_diagnostics_are_bounded(self):
        raw=b'VATIOLENS_ARCHIVE_PHASE=stage\nVATIOLENS_ARCHIVE_PHASE=merge\npsql:<stdin>:22: ERROR:  42501: permission denied for table private-secret\nDETAIL: sensitive-payload\n'
        self.assertEqual(gate.sql_diagnostic(raw),('42501','permission-denied','merge'))
        self.assertEqual(gate.sql_diagnostic(b'ERROR: cannot lock compressed chunk'),('unknown','lock-unsupported','unknown'))
        self.assertEqual(gate.sql_diagnostic(b''),('unknown','unclassified','unknown'))

    def test_archive_comparison_uses_physical_rowstore_barrier(self):
        cols=['observed_at','source_id','message_id','payload','power_mean_w']
        for verify in (True,False):
            pre,post=gate.archive_sql('grid_telemetry',cols,dt.date(2026,1,1),3,verify)
            self.assertIn('CREATE TEMP TABLE archive_current ON COMMIT DROP AS SELECT '+','.join(cols),post)
            self.assertNotIn('JOIN telemetry.',post);self.assertNotIn('to_jsonb(',post)
            self.assertIn('JOIN archive_current t',post)
            for col in cols:self.assertIn(f's.{col} IS DISTINCT FROM t.{col}',post)
            self.assertLess(post.index('CREATE TEMP TABLE archive_current'),post.index('archive key collision'))
            self.assertIn('t.observed_at IS NULL OR',post)
            if verify:
                self.assertIn('archive complete day mismatch',post);self.assertNotIn('INSERT INTO telemetry',post)
            else:
                self.assertIn('IF EXISTS (SELECT FROM archive_stage s LEFT JOIN archive_current',post)
                self.assertLess(post.index('INSERT INTO telemetry'),post.index('TRUNCATE archive_current'))
                self.assertLess(post.index('TRUNCATE archive_current'),post.index('archive restore mismatch'))

    def test_planner_diagnostics_and_location(self):
        raw=b'VATIOLENS_ARCHIVE_PHASE=validate\npsql:<stdin>:7: ERROR:  XX000: variable not found in subplan target list\nLOCATION:  fix_upper_expr_mutator, setrefs.c:3020\nDETAIL: secret\n'
        self.assertEqual(gate.sql_diagnostic(raw),('XX000','planner-target-list','validate'))
        self.assertEqual(gate.sql_location(raw),'fix_upper_expr_mutator:setrefs.c:3020')
        self.assertEqual(gate.sql_location(b'LOCATION: secret password, evil/path:1'), 'unknown')

    def test_scheduler_uses_background_counter(self):
        db=Mock()
        with patch.object(gate,'job_stats',side_effect=[(2,0),(3,0)]):gate.run_scheduler(db,[1000])
        self.assertIn('alter_job(1000, next_start',db.sql.call_args.args[0]);self.assertNotIn('run_job',db.sql.call_args.args[0])
        with patch.object(gate,'job_stats',side_effect=[(2,0),(2,1)]):
            with self.assertRaises(RuntimeError):gate.run_scheduler(db,[1000])

    def test_backup_oss_fingerprints(self):
        db=Mock();meta={'database':'vatiolens','pg_version':'170012','timescale':'2.32.2','edition':'apache','schema':[1,2,3],'views':[],'oss_views':list(oss.VIEWS)+['sealed_days']}
        line=json.dumps({'day':'2026-12-01T00:00:00+00:00','rows':2,'sha256':'a'*64})
        db.sql.side_effect=[json.dumps(meta)]+[line]*8
        m,groups=b.fingerprints(db)
        self.assertEqual(set(groups),set(b.TABLES)|{'oss_'+v for v in meta['oss_views']})
        self.assertIn('analytics_oss.sealed_days',db.sql.call_args.args[0]);self.assertIn('day::timestamp',db.sql.call_args.args[0])

if __name__=='__main__':
    os.umask(0o077);unittest.main()
