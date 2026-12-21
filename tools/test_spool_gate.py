import hashlib
import tempfile
import struct
import unittest
from pathlib import Path
from unittest.mock import patch
import spool_validation_support as gate

class SpoolGateTests(unittest.TestCase):
    def test_fifo_exact_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for i,raw in ((2,b'second'),(1,b'first')):
                (p/f'{i:020}.msg').write_bytes(hashlib.sha256(raw).digest()+raw)
            self.assertEqual(gate.records(p),[b'first',b'second'])
    def test_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'00000000000000000001.msg').write_bytes(b'bad')
            with self.assertRaises(RuntimeError):gate.records(p)
    def test_segment_exact_and_corrupt(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            def frame(raw):
                data=b'VLS1'+struct.pack('>II',len(raw),len(raw)^0xffffffff)+raw
                return data+hashlib.sha256(data).digest()
            (p/'00000000000000000001.seg').write_bytes(frame(b'one')+frame(b'two'))
            tail=p/'00000000000000000002.open';tail.write_bytes(frame(b'three'))
            self.assertEqual(gate.segment_records(p),[b'one',b'two',b'three'])
            tail.write_bytes(frame(b'three')[:-1])
            with self.assertRaises(RuntimeError):gate.segment_records(p)

if __name__=='__main__':unittest.main()
