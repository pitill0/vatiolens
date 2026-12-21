#!/usr/bin/env python3
"""Rootless native OCI acceptance and offline ARM64 cross-build; no devices or services."""
import argparse
import hashlib
import io
import json
import os
import platform
import re
import subprocess as sp
import tarfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BINARIES=('vatiolens-grid','vatiolens-inverter','vatiolens-ingestor')


def need(ok, reason):
    if not ok: raise RuntimeError(reason)


def elf_machine(data):
    need(len(data)>=64 and data[:6]==b'\x7fELF\x02\x01','expected ELF64 little-endian binary')
    return int.from_bytes(data[18:20],'little')


def verify_archive(data):
    with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as tar:
        members=tar.getmembers()
        need(len(members)==len(BINARIES) and {m.name for m in members}==set(BINARIES),'unexpected ARM64 archive members')
        for member in members:
            need(member.isfile() and member.mode & 0o111 and 64<=member.size<=64*1024*1024,'invalid ARM64 archive member')
            binary=tar.extractfile(member).read()
            need(elf_machine(binary)==183,'not AArch64 ELF')
    return hashlib.sha256(data).hexdigest()


def invoke(args, timeout=600, ok=(0,)):
    p=sp.run(args,cwd=ROOT,capture_output=True,timeout=timeout)
    if p.returncode not in ok:
        # These commands never receive credentials or hardware settings.
        print(p.stderr.decode(errors='replace')[-6000:],flush=True)
        raise RuntimeError(f'Podman {args[1]} rc={p.returncode}')
    return p


def main(work):
    need(os.geteuid()!=0,'run as the unprivileged user, not sudo')
    need(platform.machine() in ('x86_64','amd64'),'AMD64 rootless gate required')
    need(work.is_dir() and not work.is_symlink() and work.stat().st_uid==os.getuid(),'unsafe portability workspace')
    info=json.loads(invoke(['podman','info','--format','json']).stdout)
    need(info.get('host',{}).get('security',{}).get('rootless') is True,'Podman is not rootless')
    print('PODMAN_ROOTLESS=PASS',flush=True)
    suffix=work.name.rsplit('.',1)[-1].lower()
    need(re.fullmatch('[a-z0-9]+',suffix),'invalid workspace suffix')
    tags={kind:'localhost/vatiolens-038b3-'+suffix+'-'+kind+':candidate' for kind in ('build','grid','inverter')}
    for kind,tag in tags.items():
        need(sp.run(['podman','image','exists',tag]).returncode==1,'test image tag already exists or inspect failed')
        invoke(['podman','build','--build-arg','GO_IMAGE=docker.io/library/golang:1.27.4@sha256:6c84d962396dfb090cedb41e7ec9e9f979888641bb159a317a2bcb11c4f99bd5','--target',kind,'-t',tag,'-f',str(ROOT/'deploy/edge/Dockerfile'),str(ROOT)],timeout=1800)
        print('PODMAN_BUILD '+kind+'=PASS',flush=True)
    for kind in ('grid','inverter'):
        config=json.loads(invoke(['podman','image','inspect',tags[kind]]).stdout)[0]
        need(config['Architecture']=='amd64' and config['Config']['User']=='65532:65532' and config['Config']['Entrypoint']==['/usr/bin/vatiolens-'+kind],'unexpected OCI architecture/user/entrypoint')
    base=['podman','run','--rm','--network','none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges']
    cmd=base+[tags['grid'],'demo','-format','reference','-seconds','12','-seed','42']
    first=invoke(cmd).stdout;second=invoke(cmd).stdout
    rows=[json.loads(line) for line in first.splitlines()]
    need(first==second and len(rows)==12 and [x['second'] for x in rows]==list(range(12)),'rootless model is not deterministic')
    print('PODMAN_AMD64_GRID_OFFLINE=PASS',flush=True)
    p=invoke(base+['-e','VATIOLENS_LOGGER_ADDRESS=127.0.0.1:9','-e','VATIOLENS_LOGGER_SERIAL=1','-e','VATIOLENS_MQTT_BROKER=tcp://127.0.0.1:9','-e','VATIOLENS_ACCEPT_CANDIDATE=no',tags['inverter']],ok=(1,))
    need(b'explicit VATIOLENS_ACCEPT_CANDIDATE=yes required' in p.stderr,'inverter opt-in rejection not observed')
    print('PODMAN_AMD64_INVERTER_OPTIN=PASS',flush=True)
    # Build stage already contains the downloaded Go modules. No network or physical devices.
    script='set -eu; mkdir -p /tmp/arm64; '+ '; '.join('CGO_ENABLED=0 GOOS=linux GOARCH=arm64 GOTOOLCHAIN=local go build -mod=readonly -trimpath -o /tmp/arm64/'+n+' ./cmd/'+n for n in BINARIES)+'; tar -C /tmp/arm64 -czf - '+' '.join(BINARIES)
    data=invoke(['podman','run','--rm','--network','none',tags['build'],'sh','-ec',script],timeout=900).stdout
    digest=verify_archive(data)
    path=work/'vatiolens-arm64-candidate.tar.gz'
    with path.open('xb') as f:f.write(data)
    path.chmod(0o600)
    print(f'ARM64_CROSS_BUILD=PASS binaries=3 sha256={digest} archive={path}',flush=True)
    print('ARM64_NATIVE_EXECUTION=NOT_TESTED',flush=True)
    print('EDGE_PORTABILITY_GATE=PASS (rootless AMD64 and ARM64 cross-build)',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('work',type=Path);a=p.parse_args()
    try:main(a.work)
    except (RuntimeError, ValueError, OSError, KeyError, sp.TimeoutExpired,tarfile.TarError) as e:
        raise SystemExit('EDGE_PORTABILITY_FAIL '+(str(e) if isinstance(e,RuntimeError) else type(e).__name__)) from None
