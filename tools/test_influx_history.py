import json
import unittest
import re
import sqlite3
from unittest.mock import patch
from types import SimpleNamespace
import tempfile
from pathlib import Path
import influx_history as h

class HistoryTests(unittest.TestCase):
    def fields(self,table='grid_telemetry'):
        names=h.TABLES[table][1]
        v={k:('1' if k not in h.TEXT else 'unverified') for k in names}
        v['message_id']='a'*64
        if table=='grid_telemetry': v.update(window_start_elapsed_s='0',window_end_elapsed_s='1')
        return v
    def test_exact_ns_and_origin(self):
        n=1760000000123456789
        p=h.convert('grid_telemetry','grid-meter-01',n,self.fields())
        self.assertEqual(p['observed_at'][-8:],'.123456Z')
        self.assertEqual(h.gate.ns(p['timestamp_utc']),n)
        self.assertEqual(p['record_origin'],'influxdb2')
        self.assertEqual(p['payload']['kind'],h.PREFIX)
        self.assertEqual(p['payload_sha256'],h.digest(h.canonical(p['payload'])))
    def test_missing_power_nullable(self):
        v=self.fields(); del v['power_mean_w']; self.assertIsNone(h.convert('grid_telemetry','grid-meter-01',1,v)['power_mean_w'])
    def test_missing_required(self):
        v=self.fields(); del v['quality']
        with self.assertRaises(RuntimeError): h.convert('grid_telemetry','grid-meter-01',1,v)
    def test_nonfinite(self):
        v=self.fields(); v['power_mean_w']='NaN'
        with self.assertRaises(RuntimeError): h.convert('grid_telemetry','grid-meter-01',1,v)
    def test_duplicate_field(self):
        r={'_measurement':'grid_telemetry','source_id':'grid-meter-01','_time':h.stamp(10),'_field':'quality','_value':'ok'}
        with self.assertRaises(RuntimeError): h.collect([r,r],'grid_telemetry','grid-meter-01',0,20)
    def test_inverter_contract(self):
        v=h.convert('inverter_telemetry','inverter-01',1,self.fields('inverter_telemetry'))
        self.assertEqual(v['battery_soc_pct'],1); self.assertEqual(v['topic'],'vatiolens/v1/inverter-01/inverter/telemetry')
    def test_sql_insert_only(self):
        data=h.canonical([h.convert('grid_telemetry','grid-meter-01',1,self.fields())]); sql=h.batch_sql('grid_telemetry',data,True)
        self.assertIn('DO NOTHING',sql); self.assertNotIn('DO UPDATE',sql); self.assertIn('history timestamp identity conflict',sql)
        self.assertIn('FROM stage WHERE true ON CONFLICT',sql); self.assertIn(r'\set history_inserted :ROW_COUNT',sql); self.assertIn('PVA01',sql); self.assertIn('PVA02',sql); self.assertIn('t.observed_at BETWEEN',sql)
        self.assertNotIn('INSERT INTO telemetry.',h.batch_sql('grid_telemetry',data,False))
    def _reconciliation_queries(self, table, write):
        source=h.TABLES[table][0]
        row=h.convert(table,source,1760000000123456789,self.fields(table))
        sql=h.batch_sql(table,h.canonical([row]),write)
        # Execute the actual generated predicate with a relational test engine.
        # The only dialect adaptation is removal of fixed PostgreSQL time casts;
        # DO/psql/TimescaleDB integration is exercised by the isolated remote gate.
        lines=sql.splitlines()
        for line in lines:
            self.assertEqual(line.count('('),line.count(')'),line[:120])
        queries=re.findall(r' IF EXISTS \((SELECT 1 .*?)\) THEN RAISE EXCEPTION',sql)
        self.assertEqual(len(queries),2)
        return row,[q.replace('::timestamptz','') for q in queries]

    def _check_rows(self, table, row, targets, expected, write=True):
        _,queries=self._reconciliation_queries(table,write)
        # Stage and target share the fixed, generated contract's column names.
        cols=list(row)
        definitions=','.join(f'"{k}"' for k in cols)
        placeholders=','.join('?' for _ in cols)
        with sqlite3.connect(':memory:') as db:
            db.create_function('greatest',-1,max)
            db.execute("ATTACH DATABASE ':memory:' AS telemetry")
            db.execute(f'CREATE TABLE stage ({definitions})')
            db.execute(f'CREATE TABLE telemetry.{table} ({definitions})')
            def values(r):
                return [h.canonical(r[k]).decode() if isinstance(r[k],dict) else r[k] for k in cols]
            db.execute(f'INSERT INTO stage VALUES ({placeholders})',values(row))
            db.executemany(f'INSERT INTO telemetry.{table} VALUES ({placeholders})',[values(r) for r in targets])
            self.assertEqual(tuple(bool(db.execute(q).fetchone()) for q in queries),expected)

    def test_reconcile_both_tables_and_modes(self):
        for table in h.TABLES:
            for write in (False,True):
                with self.subTest(table=table,write=write):
                    row,_=self._reconciliation_queries(table,write)
                    self._check_rows(table,row,[row],(False,False),write)
                    self._check_rows(table,row,[],(True,False),write)
                    self._check_rows(table,row,[dict(row,quality='different')],(True,False),write)
                    self._check_rows(table,row,[dict(row,observed_ns=row['observed_ns']+1)],(True,False),write)
                    self._check_rows(table,row,[row,dict(row,message_id='b'*64)],(False,True),write)

    def test_reconcile_numeric_null_and_tolerance(self):
        for table,key in [('grid_telemetry','power_mean_w'),('inverter_telemetry','battery_soc_pct')]:
            with self.subTest(table=table):
                row,_=self._reconciliation_queries(table,True)
                self._check_rows(table,row,[dict(row,**{key:1+5e-11})],(False,False))
                self._check_rows(table,row,[dict(row,**{key:1+5e-8})],(True,False))
                self._check_rows(table,row,[dict(row,**{key:None})],(True,False))
                empty=dict(row,**{key:None})
                self._check_rows(table,empty,[row],(True,False))
                self._check_rows(table,empty,[empty],(False,False))
                high=dict(row,**{key:1e6})
                self._check_rows(table,high,[dict(row,**{key:1e6+5e-5})],(False,False))
                self._check_rows(table,high,[dict(row,**{key:1e6+5e-4})],(True,False))

    def test_reconcile_native_and_imported_provenance(self):
        for table in h.TABLES:
            row,_=self._reconciliation_queries(table,True)
            changed=dict(row,payload_sha256='b'*64,payload={'original':True})
            self._check_rows(table,row,[changed],(True,False))
            self._check_rows(table,row,[dict(changed,record_origin='mqtt')],(False,False))
            self._check_rows(table,row,[dict(row,payload={'different':True})],(True,False))

    def test_scope_and_half_open(self):
        r={'_measurement':'grid_telemetry','source_id':'grid-meter-01','_time':h.stamp(20),'_field':'quality','_value':'ok'}
        with self.assertRaises(RuntimeError): h.collect([r],'grid_telemetry','grid-meter-01',0,20)

    def test_psql_error_redaction(self):
        import contextlib, io
        result=SimpleNamespace(returncode=3,stdout=b'HISTORY_SQL_STEP=stage\nHISTORY_SQL_STEP=insert\n',stderr=b'psql:<stdin>:7: ERROR:  23514\nPRIVATE PAYLOAD')
        with patch.object(h.sp,'run',return_value=result), contextlib.redirect_stdout(io.StringIO()) as buf:
            with self.assertRaisesRegex(RuntimeError,'sqlstate=23514 step=insert'): h.psql('db','private SQL',engine=('docker',))
        self.assertIn('line=7',buf.getvalue()); self.assertNotIn('PRIVATE',buf.getvalue())
    def test_psql_success_markers(self):
        result=SimpleNamespace(returncode=0,stdout=b'HISTORY_SQL_STEP=count\n{"inserted":1}\nHISTORY_SQL_STEP=finish\n',stderr=b'')
        with patch.object(h.sp,'run',return_value=result): self.assertEqual(h.psql('db','sql',engine=('docker',)),'{'+'"inserted":1}')
    def test_manifest_validation(self):
        with tempfile.TemporaryDirectory() as d:
            w=Path(d); m={'cutoff_ns':20,'batches':[],'sources':{}}
            for t,(source,_) in h.TABLES.items():
                row=h.convert(t,source,10,self.fields(t)); data=h.canonical([row]); name=t+'-000000.json'; (w/name).write_bytes(data)
                m['batches'].append(dict(file=name,table=t,count=1,sha256=h.digest(data)))
                m['sources'][t]=dict(source=source,first_ns=10,last_ns=10,points=1)
            (w/'manifest.json').write_bytes(h.canonical(m)); h.validate_manifest(w)
            (w/m['batches'][0]['file']).write_bytes(b'bad')
            with self.assertRaisesRegex(RuntimeError,'archive integrity'): h.validate_manifest(w)

if __name__=='__main__': unittest.main()
