# Exact-capture regression: Ethernet/IPv4, one complete frame per payload.
import struct,collections,statistics,json,datetime
import sys, tarfile, hashlib
archive=sys.argv[1]
assert hashlib.sha256(open(archive,'rb').read()).hexdigest()=='6e632829c8dc4f293fd7c5ffb19d005ead6d9c91f6d4aa0f5f84f67d3afa356c'
with tarfile.open(archive) as tf:
 p=tf.extractfile('./DURING.pcap').read()
 rows=[json.loads(l) for l in tf.extractfile('./live.json')]
assert p[:4]==bytes.fromhex('d4c3b2a1') and struct.unpack_from('<I',p,20)[0]==1
p=p; pos=24; pending=None; pairs=[]; responses=collections.Counter(); reqs=collections.Counter(); seen=set(); overlaps=0
def crc(d):
 c=65535
 for x in d:
  c^=x
  for _ in range(8):c=(c>>1)^ (0xa001 if c&1 else 0)
 return c
while pos<len(p):
 s,u,n,o=struct.unpack_from('<IIII',p,pos); pos+=16; b=p[pos:pos+n]; pos+=n
 if b[12:14]!=b'\x08\x00':continue
 ip=b[14:]; h=(ip[0]&15)*4; t=ip[h:]; a,z=struct.unpack_from('!HH',t); d=t[(t[12]>>4)*4:struct.unpack_from('!H',ip,2)[0]-h]; tm=s+u/1e6
 if not d:continue
 key=(a,z,t[4:8],d)
 if key in seen:continue
 seen.add(key)
 assert d[0]==165 and d[-1]==21 and len(d)==int.from_bytes(d[1:3],'little')+13 and sum(d[1:-2])%256==d[-2]
 if a!=8899:
  assert d[3:5]==b'\x10\x45'
  assert crc(d[26:-2])==0 and d[27]==3
  if pending:overlaps+=1;raise ValueError('overlap')
  pending=(a,tm,d);reqs[a]+=1
 elif d[3:5]==b'\x10\x15':
  assert crc(d[25:-2])==0 and d[26]==3
  responses[z,d]+=1
  if pending and pending[0]==z:
   a0,t0,r=pending; start,count=struct.unpack_from('!HH',r,28)
   assert d[5]==r[5] and d[7:11]==r[7:11] and d[25]==r[26] and d[27]==count*2
   pairs.append((z,t0,tm,start,count,d));pending=None
assert pending is None
assert reqs=={35858:177,40878:114}
assert len(pairs)==291
assert all(responses[35858,d]==responses[40878,d] for z,d in responses)
print('requests',reqs,'pairs',collections.Counter(x[0] for x in pairs),'overlap',overlaps)
print('broadcast identical', all(responses[35858,d]==responses[40878,d] for z,d in responses))
v=[x for x in pairs if x[0]==40878]; ha=[x for x in pairs if x[0]==35858]; lat=[x[2]-x[1] for x in v];print('latency',min(lat),statistics.mean(lat),max(lat)); margins=[min(y[1]-x[2] for y in ha if y[1]>x[2]) for x in v[1:-2:2]];print('min margin',min(margins));print('HA period',min(b[1]-a[1] for a,b in zip(ha[::3],ha[3::3])),max(b[1]-a[1] for a,b in zip(ha[::3],ha[3::3])))
fields={'pv1_w':(186,1,False),'pv2_w':(187,1,False),'battery_w':(190,1,True),'battery_soc_pct':(184,1,False),'battery_v':(183,.01,False),'battery_a':(191,.01,True),'battery_temp_c':(182,.1,False),'grid_w':(169,1,True),'load_w':(178,1,False),'inverter_w':(175,1,True),'grid_v':(150,.1,False),'grid_hz':(79,.01,False),'pv_daily_kwh':(108,.1,False),'load_daily_kwh':(84,.1,False),'battery_charge_daily_kwh':(70,.1,False),'battery_discharge_daily_kwh':(71,.1,False),'grid_bought_daily_kwh':(76,.1,False),'grid_sold_daily_kwh':(77,.1,False)}
assert len(rows)==len(v)//2
for row,a,b in zip(rows,v[::2],v[1::2]):
 regs={}
 for x in (a,b):regs.update({x[3]+i:w for i,w in enumerate(struct.unpack('!'+str(x[4])+'H',x[5][28:-4]))})
 for name,(addr,scale,sgn) in fields.items():
  w=regs[addr];w=w-65536 if sgn and w>=32768 else w;w=w-1000 if name=='battery_temp_c' else w
  assert abs(w*scale-row['values'][name])<1e-8,(name,w,row['values'][name])
print('all values verified',len(rows)*len(fields))
