# Narrow extractor for this exact SLL2 IPv4 capture; not a general TCP reassembler.
import struct,json,base64,sys,hashlib
p=open(sys.argv[1],'rb').read();assert hashlib.sha256(p).hexdigest()=='1721580b6e7dcbab4568eec13b398859b2578a48ee579ef59323623186238056'
assert p[:4]==bytes.fromhex('d4c3b2a1') and struct.unpack_from('<I',p,20)[0]==276
i=24;pending=None;out=[]
while i<len(p):
 _,_,n,o=struct.unpack_from('<IIII',p,i);assert n==o;b=p[i+16:i+16+n];assert len(b)==n;i+=16+n;ip=b[20:];assert ip[0]>>4==4 and ip[9]==6;h=(ip[0]&15)*4;t=ip[h:];d=t[(t[12]>>4)*4:];
 if not d or d==bytes(6):continue
 assert d[0]==165 and len(d)==struct.unpack_from('<H',d,1)[0]+13
 if d[4]==0x47:continue
 if d[4]==0x45:assert pending is None;pending=d
 elif d[4]==0x15:
  assert pending is not None;out.append(dict(Request=base64.b64encode(pending).decode(),Response=base64.b64encode(d).decode()));pending=None
 else:raise ValueError('unknown frame')
assert pending is None and len(out)==30
with open(sys.argv[2],'w') as f:json.dump(out,f)
