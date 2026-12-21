#!/usr/bin/env python3
import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from lifecycle_sql import LIFECYCLE, VIEWS, definitions, compare_query, refresh_sql, sizing, sizing_sql

class LifecycleTests(unittest.TestCase):
    def test_definitions(self):
        self.assertEqual(tuple(definitions()), VIEWS)
        for name,q in definitions().items():
            for field in ('source_id','schema_version','quality','sign_convention','record_origin'):
                self.assertIn(field,q)
            self.assertIn('time_bucket',q)
            if name.startswith('grid'):
                self.assertIn('power_sample_sum',q)
                self.assertIn('power_mean_w IS NOT NULL AND sample_count > 0',q)
                self.assertIn('sum(positive_energy_estimate_wh::numeric)',q)
            else:
                self.assertNotIn('daily_kwh',q)
        self.assertIn('Europe/Madrid',definitions()['grid_daily'])
    def test_explicit_and_no_retention(self):
        q=(LIFECYCLE/'aggregates.sql').read_text()
        self.assertEqual(q.count('WITH NO DATA;'),5)
        self.assertEqual(q.count('timescaledb.materialized_only=true'),5)
        p=(LIFECYCLE/'policies.sql').read_text()
        self.assertEqual(p.count('add_continuous_aggregate_policy'),5)
        self.assertEqual(p.count('add_columnstore_policy'),2)
        self.assertNotIn('add_retention_policy',p)
        self.assertNotIn('drop_chunks',p)
        self.assertNotIn('lifecycle', (LIFECYCLE.parent.parent/'standalone-sql/bootstrap.py').read_text())
    def test_columnstore(self):
        q=(LIFECYCLE/'columnstore.sql').read_text()
        self.assertEqual(q.count("timescaledb.segmentby='source_id'"),2)
        self.assertEqual(q.count('observed_at DESC, message_id ASC'),2)
        self.assertNotIn('add_columnstore_policy',q)
    def test_compare_and_refresh(self):
        for n in VIEWS:
            self.assertEqual(compare_query(n).count('EXCEPT ALL'),2)
            self.assertIn('2026-01-01 00:00:00+00',refresh_sql(n,'2026-01-01','2026-01-02'))
        for args in [('x','2026-01-01','2026-01-02'),('grid_1m','2026-01-02','2026-01-01'),('grid_1m',"';",'2026-01-02')]:
            with self.assertRaises(ValueError):refresh_sql(*args)
    def test_projection(self):
        rows=[dict(table=t,rows=100,bytes=10000,chunks=1,compressed_chunks=0,span_s=99,first='private',last='private') for t in ('grid_telemetry','inverter_telemetry')]
        s=StringIO()
        with redirect_stdout(s):sizing(lambda q:'\n'.join(map(json.dumps,rows)),'TEST')
        out=[json.loads(line.split(' ',1)[1]) for line in s.getvalue().splitlines()]
        self.assertEqual(out[0]['projected_90d_bytes'],777600000)
        self.assertEqual(out[1]['projected_90d_bytes'],25920000)
        self.assertNotIn('private',s.getvalue())
        self.assertIn('BEGIN READ ONLY',sizing_sql())
        self.assertIn('ROLLBACK;',sizing_sql())

    def test_synthetic_benchmark(self):
        from lifecycle_validation_support import benchmark_sql
        for k,step in [('grid',1),('inverter',30)]:
            q=benchmark_sql(k,'a'*64,0)
            self.assertIn(f"INTERVAL '{step} seconds'",q)
            self.assertIn('jsonb_populate_record',q)
            self.assertIn('payload_sha256',q)
            self.assertIn('observed_ns',q)
        with self.assertRaises(RuntimeError):benchmark_sql('grid',"';",0)

    def test_batch_windows(self):
        from lifecycle_validation_support import benchmark_sql, BENCHMARK_BATCHES, BENCHMARK_BATCH_SECONDS
        import datetime as dt
        import re
        for k,step in [('grid',1),('inverter',30)]:
            windows=[]
            for i in range(BENCHMARK_BATCHES):
                q=benchmark_sql(k,'a'*64,i)
                bounds=re.findall(r"'(2026-10-2[56]T[^']+)'::timestamptz",q)
                self.assertEqual(len(bounds),2)
                windows.append(tuple(map(dt.datetime.fromisoformat,bounds)))
                self.assertIn('prepared AS MATERIALIZED',q)
                self.assertIn('SELECT (row_data).* FROM prepared RETURNING 1',q)
                self.assertEqual(q.count('jsonb_populate_record'),1)
                self.assertIn("SET statement_timeout='60s'",q)
            self.assertTrue(all(b-a==dt.timedelta(seconds=BENCHMARK_BATCH_SECONDS) for a,b in windows))
            self.assertTrue(all(a[1]==b[0] for a,b in zip(windows,windows[1:])))
            self.assertEqual((windows[-1][1]-windows[0][0]).total_seconds()/step,86400//step)
        for invalid in (-1,24,True,'0'):
            with self.assertRaises(RuntimeError):benchmark_sql('grid','a'*64,invalid)

    def test_batch_counts_and_fail_closed(self):
        from lifecycle_validation_support import load_benchmark
        from unittest.mock import patch
        with patch('lifecycle_validation_support.checked_sql',return_value='3600') as sql, redirect_stdout(StringIO()):
            self.assertEqual(load_benchmark(None,'grid','a'*64),86400)
            self.assertEqual(sql.call_count,24)
        with patch('lifecycle_validation_support.checked_sql',return_value='120') as sql, redirect_stdout(StringIO()):
            self.assertEqual(load_benchmark(None,'inverter','a'*64),2880)
            self.assertEqual(sql.call_count,24)
        with patch('lifecycle_validation_support.checked_sql',side_effect=['3600','3599']) as sql, redirect_stdout(StringIO()):
            with self.assertRaises(RuntimeError):load_benchmark(None,'grid','a'*64)
            self.assertEqual(sql.call_count,2)

    def test_sql_failure_classification(self):
        from lifecycle_validation_support import sql_failure
        self.assertEqual(sql_failure(b'ERROR:  57014: canceling statement due to statement timeout'),('57014','statement-timeout'))
        self.assertEqual(sql_failure(b'ERROR:  57014: canceled by user'),('57014','query-canceled'))
        self.assertEqual(sql_failure(b'ERROR:  55P03: private details'),('55P03','lock-unavailable'))
        self.assertEqual(sql_failure(b'ERROR:  42601: private details'),('42601','sql-error'))
        self.assertEqual(sql_failure(b'private details'),('unknown','client-or-sql-error'))

    def test_edition_boundary(self):
        from lifecycle_validation_support import check_edition, community_digest, OSS_DIGEST, sql_failure
        for name in ('aggregates','columnstore','policies'):
            q=(LIFECYCLE/(name+'.sql')).read_text()
            self.assertIn("current_setting('timescaledb.license', true) IS DISTINCT FROM 'timescale'",q)
        with redirect_stdout(StringIO()):
            check_edition(lambda q:'apache','apache')
            check_edition(lambda q:'timescale','timescale')
            with self.assertRaises(RuntimeError):check_edition(lambda q:'apache','timescale')
            with self.assertRaises(RuntimeError):check_edition(lambda q:'unexpected','apache')
        self.assertEqual(sql_failure(b'ERROR:  0A000: functionality not supported under the current license "ApacheOnly"'),('0A000','edition-license'))
        self.assertEqual(sql_failure(b'ERROR:  0A000: unsupported feature'),('0A000','unsupported-feature'))
        valid='sha256:'+'1'*64
        self.assertEqual(community_digest(('Digest: '+valid+'\n').encode()),'timescale/timescaledb@'+valid)
        for value in (b'',('Digest: '+OSS_DIGEST+'\n').encode(),('Digest: '+valid+'\nDigest: '+valid+'\n').encode()):
            with self.assertRaises(RuntimeError):community_digest(value)


if __name__=='__main__':unittest.main()
