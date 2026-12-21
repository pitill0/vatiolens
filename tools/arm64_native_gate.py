#!/usr/bin/env python3
"""Native execution of the accepted cross-build; offline scratch OCI harness, no devices."""
import argparse
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess as sp
import tarfile
from pathlib import Path
from edge_portability import BINARIES, verify_archive, need

GRID=['demo','-format','reference','-seconds','12','-seed','42']
INV={'VATIOLENS_LOGGER_ADDRESS':'127.0.0.1:9','VATIOLENS_LOGGER_SERIAL':'1','VATIOLENS_MQTT_BROKER':'tcp://127.0.0.1:9','VATIOLENS_ACCEPT_CANDIDATE':'no'}


def call(cmd, env=None, ok=0, timeout=120):
    p=sp.run(cmd,env=env,capture_output=True,timeout=timeout)
    if p.returncode!=ok:
        print(p.stderr.decode(errors='replace')[-2000:],flush=True)
        raise RuntimeError(f'command failed rc={p.returncode} expected={ok}')
    return p


def model(raw):
    rows=[json.loads(line) for line in raw.splitlines()]
    need(len(rows)==12 and [x['second'] for x in rows]==list(range(12)),'invalid model output')
    return hashlib.sha256(raw).hexdigest()


def engine():
    for cmd in (['podman'],['docker'],['sudo','-n','docker']):
        if shutil.which(cmd[0]) and sp.run(cmd+['info'],stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=30).returncode==0:return cmd
    raise RuntimeError('no usable native Podman or Docker engine; configure access first')


def main(work,digest):
    need(platform.machine() in ('aarch64','arm64'),'not an ARM64 host')
    need(os.geteuid()!=0,'run as ordinary user')
    need(work.is_dir() and not work.is_symlink() and work.stat().st_uid==os.getuid(),'unsafe workspace')
    need(re.fullmatch('[0-9a-f]{64}',digest) is not None,'invalid expected hash')
    data=(work/'arm64.tar.gz').read_bytes();need(verify_archive(data)==digest,'ARM64 archive hash mismatch')
    bin_dir=work/'bin';bin_dir.mkdir(mode=0o700)
    with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as tar:
        for n in BINARIES:
            p=bin_dir/n;p.write_bytes(tar.extractfile(n).read());p.chmod(0o755)
    print('ARM64_ARCHIVE=PASS sha256='+digest,flush=True)
    empty={'PATH':'/usr/bin:/bin','LANG':'C','TZ':'UTC'}
    native=call([str(bin_dir/BINARIES[0])]+GRID,env=empty).stdout
    need(call([str(bin_dir/BINARIES[0])]+GRID,env=empty).stdout==native,'native model is nondeterministic')
    print('ARM64_NATIVE_GRID=PASS model_sha256='+model(native),flush=True)
    need(b'explicit VATIOLENS_ACCEPT_CANDIDATE=yes required' in call([str(bin_dir/BINARIES[1])],env=empty|INV,ok=1).stderr,'native inverter opt-in failure')
    print('ARM64_NATIVE_INVERTER_OPTIN=PASS',flush=True)
    need(b'invalid MQTT URL' in call([str(bin_dir/BINARIES[2])],env=empty,ok=1).stderr,'native ingestor validation failure')
    print('ARM64_NATIVE_INGESTOR_CONFIG=PASS',flush=True)
    d=engine();suffix=work.name.rsplit('.',1)[-1].lower();need(re.fullmatch('[a-z0-9]+',suffix),'invalid workspace name')
    for name in BINARIES:
        context=work/name;context.mkdir(mode=0o700)
        shutil.copy2(bin_dir/name,context/name)
        (context/'Dockerfile').write_text(f'FROM scratch\nCOPY {name} /usr/bin/{name}\nUSER 65532:65532\nENTRYPOINT ["/usr/bin/{name}"]\n')
        tag='localhost/vatiolens-038b3b-'+suffix+'-'+name+':test'
        need(sp.run(d+['image','inspect',tag],stdout=sp.DEVNULL,stderr=sp.DEVNULL).returncode!=0,'image tag already exists')
        call(d+['build','--network','none','-t',tag,str(context)],timeout=240)
        try:
            info=json.loads(call(d+['image','inspect',tag]).stdout)[0]
            need(info['Architecture']=='arm64' and info['Config']['User']=='65532:65532' and info['Config']['Entrypoint']==['/usr/bin/'+name],'OCI identity mismatch')
            base=d+['run','--rm','--network','none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges']
            if name==BINARIES[0]:need(call(base+[tag]+GRID).stdout==native,'native vs OCI model mismatch')
            elif name==BINARIES[1]:
                opts=[v for k,x in INV.items() for v in ('-e',k+'='+x)]
                need(b'explicit VATIOLENS_ACCEPT_CANDIDATE=yes required' in call(base+opts+[tag],ok=1).stderr,'OCI opt-in failure')
            else:need(b'invalid MQTT URL' in call(base+[tag],ok=1).stderr,'OCI ingestor config failure')
            print('ARM64_OCI_OFFLINE_'+name.upper().replace('-','_')+'=PASS',flush=True)
        finally:
            call(d+['rmi',tag])
    print('ARM64_NATIVE_OFFLINE_GATE=PASS',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('work',type=Path);p.add_argument('sha');a=p.parse_args()
    try:main(a.work,a.sha)
    except (RuntimeError,ValueError,OSError,KeyError,sp.TimeoutExpired,tarfile.TarError) as e:
        raise SystemExit('ARM64_GATE_FAIL '+(str(e) if isinstance(e,RuntimeError) else type(e).__name__)) from None
