"""Spool/segment fixture decoding and integrity checks.
Extracted from the historical reference implementation; no implicit site discovery.
"""
import hashlib
import struct
from grafana_query_support import need

def records(directory):
    out = []
    for path in sorted(directory.glob('*.msg')):
        raw = path.read_bytes()
        need(len(raw) > 32 and hashlib.sha256(raw[32:]).digest() == raw[:32], 'invalid spool checksum')
        out.append(raw[32:])
    return out

def segment_records(directory):
    out = []
    paths = sorted([*directory.glob('*.seg'), *directory.glob('*.open')])
    for path in paths:
        raw = path.read_bytes()
        count = 0
        while raw:
            need(len(raw) >= 44 and raw[:4] == b'VLS1', 'invalid segment header')
            size, complement = struct.unpack('>II', raw[4:12])
            need(0 < size <= 65536 and complement == (size ^ 0xffffffff), 'invalid segment length')
            end = 12 + size
            need(len(raw) >= end + 32 and hashlib.sha256(raw[:end]).digest() == raw[end:end+32], 'invalid segment checksum')
            out.append(raw[12:end]); raw = raw[end+32:]; count += 1
        need(0 < count <= 32, 'invalid segment frame count')
    return out
