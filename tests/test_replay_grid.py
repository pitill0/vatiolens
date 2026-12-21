import struct
import unittest
from tools.replay_grid import REQUEST, crc16, decode


def transaction(power):
    r=b'\x01\x04\x0c'+struct.pack('>fff',power,0,0)
    return REQUEST+r+struct.pack('<H',crc16(r))


def chunks(raw):
    return [dict(offset=i,length=len(raw[i:i+7]),hex=raw[i:i+7].hex(),elapsed_s=i/1000)
            for i in range(0,len(raw),7)]


class ReplayTests(unittest.TestCase):
    def test_known_crc(self):
        self.assertEqual(crc16(REQUEST[:-2]),0x0bb0)
        self.assertEqual(crc16(bytes.fromhex('01040c4275e9aa0000000000000000849c')),0)

    def test_signed_and_split_chunks(self):
        raw=b'\0\0'+transaction(61.5)+transaction(-25)+REQUEST[:3]
        rows,prefix,tail=decode(raw,chunks(raw))
        self.assertEqual((prefix,tail),(2,3))
        self.assertEqual([r['grid_active_power_w'] for r in rows],[61.5,-25])

    def test_bad_crc(self):
        raw=bytearray(transaction(10)); raw[12]^=1
        with self.assertRaises(ValueError): decode(raw,chunks(raw))

    def test_chunk_mismatch(self):
        raw=transaction(10); c=chunks(raw); c[1]['offset']+=1
        with self.assertRaises(ValueError): decode(raw,c)

    def test_unexpected_request(self):
        raw=transaction(10)+bytes(25)
        with self.assertRaises(ValueError): decode(raw,chunks(raw))

    def test_nonfinite(self):
        raw=transaction(float('nan'))
        with self.assertRaises(ValueError): decode(raw,chunks(raw))
