import datetime, hashlib, json, struct, sys, tarfile
archive, output = sys.argv[1:]
assert hashlib.sha256(open(archive,'rb').read()).hexdigest()=='07a8348b63f75aea864b1856acb0c346cecd6a1b7d9d93eb834a16bbdf77c4f7'
with tarfile.open(archive) as t:
    b=t.extractfile('./DURING.pcap').read()
assert b[:4]==bytes.fromhex('d4c3b2a1') and struct.unpack_from('<I',b,20)[0]==1
pos=24; rows=[]; seen=set()
while pos<len(b):
    sec,us,n,orig=struct.unpack_from('<IIII',b,pos);pos+=16
    f=b[pos:pos+n];pos+=n;assert len(f)==n==orig
    if f[12:14]!=b'\x08\x00':continue
    ip=f[14:];ih=(ip[0]&15)*4
    if ip[9]!=6:continue
    tcp=ip[ih:];sp,dp,seq=struct.unpack_from('!HHI',tcp);th=(tcp[12]>>4)*4
    d=tcp[th:int.from_bytes(ip[2:4],'big')-ih]
    if sp!=8899 or dp!=35858 or len(d) not in (252,232,92):continue
    assert d[0]==165 and d[-1]==21 and d[3:5]==b'\x10\x15' and int.from_bytes(d[1:3],'little')+13==len(d)
    assert sum(d[1:-2])%256==d[-2] and d[25:27]==b'\x01\x03' and d[27]+32==len(d)
    crc=65535
    for x in d[25:-4]:
        crc^=x
        for _ in range(8):crc=(crc>>1)^ (0xa001 if crc&1 else 0)
    assert crc==int.from_bytes(d[-4:-2],'little')
    if seq in seen:continue
    seen.add(seq)
    rows.append(dict(At=datetime.datetime.fromtimestamp(sec+us/1e6,datetime.timezone.utc).isoformat(),Sequence=d[5],LoggerSequence=d[6],Count=d[27]//2))
assert len(rows)==180 and [r['Count'] for r in rows]==[110,100,30]*60
json.dump(rows,open(output,'w'))
print('PCAP: 180 validated HA response frames, 60 complete fingerprints')
