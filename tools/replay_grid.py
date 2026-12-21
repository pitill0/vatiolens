#!/usr/bin/env python3
"""Strict offline reference decoder for observed SDM230 transaction profile.
Not a live stream parser; no serial, network or device access.
"""
import argparse
import bisect
import csv
import hashlib
import json
import math
import statistics
import struct
from pathlib import Path

REQUEST = bytes.fromhex('01 04 00 0c 00 06 b0 0b')


def crc16(data):
    crc = 0xffff
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xa001 if crc & 1 else 0)
    return crc


def decode(raw, chunks):
    ends, times = [], []
    offset = 0
    for chunk in chunks:
        data = bytes.fromhex(chunk['hex'])
        t = float(chunk['elapsed_s'])
        if (not data or chunk['offset'] != offset or chunk['length'] != len(data)
                or raw[offset:offset+len(data)] != data or not math.isfinite(t)
                or t < 0 or (times and t < times[-1])):
            raise ValueError('Invalid capture chunk or timestamp')
        offset += len(data)
        ends.append(offset)
        times.append(t)
    if offset != len(raw):
        raise ValueError('Capture length mismatch')
    start = raw.find(REQUEST)
    if start < 0 or start >= 25:
        raise ValueError('No initial observed request in expected window')
    rows = []
    pos = start
    while pos + 25 <= len(raw):
        q, r = raw[pos:pos+8], raw[pos+8:pos+25]
        if q != REQUEST or crc16(q) or r[:3] != b'\x01\x04\x0c' or crc16(r):
            raise ValueError(f'Unexpected transaction or CRC at offset {pos}')
        values = struct.unpack('>fff', r[3:15])
        if not all(map(math.isfinite, values)):
            raise ValueError(f'Non-finite measurement at offset {pos}')
        rows.append(dict(offset=pos, elapsed_s=times[bisect.bisect_left(ends,pos+25)],
                         grid_active_power_w=values[0], raw_000e=values[1], raw_0010=values[2]))
        pos += 25
    if not rows:
        raise ValueError('No complete transactions')
    # Only a prefix of the expected request/response profile may remain.
    tail = raw[pos:]
    if tail[:8] != REQUEST[:min(8,len(tail))] or (len(tail)>8 and tail[8:11] != b'\x01\x04\x0c'[:min(3,len(tail)-8)]):
        raise ValueError('Unexpected trailing bytes')
    return rows, start, len(tail)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('chunks', type=Path)
    parser.add_argument('--output-prefix', type=Path, required=True)
    args = parser.parse_args()
    raw = args.binary.read_bytes()
    chunks = [json.loads(line) for line in args.chunks.read_text().splitlines()]
    rows, prefix, tail = decode(raw,chunks)
    powers = [r['grid_active_power_w'] for r in rows]
    span = rows[-1]['elapsed_s']-rows[0]['elapsed_s']
    summary = dict(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw), chunks=len(chunks),
                   complete_transactions=len(rows), valid_frames=2*len(rows),
                   leading_unclassified_bytes=prefix, trailing_partial_bytes=tail,
                   min_w=min(powers), max_w=max(powers), mean_w=statistics.mean(powers),
                   last_w=powers[-1], response_rate_hz=(len(rows)-1)/span if span>0 else None,
                   raw_000e_all_zero=all(r['raw_000e']==0 for r in rows),
                   raw_0010_all_zero=all(r['raw_0010']==0 for r in rows),
                   sign_convention='unverified', time_basis='relative USB read completion')
    with Path(str(args.output_prefix)+'.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    Path(str(args.output_prefix)+'.json').write_text(json.dumps({'summary':summary,'samples':rows},indent=2,allow_nan=False)+'\n')
    print(json.dumps(summary,indent=2,allow_nan=False))


if __name__ == '__main__':
    main()
