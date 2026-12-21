#!/usr/bin/env python3
"""Run each unit-test module in its own Python process and fail on any error.
Integration runners require explicit isolated services or fixtures; see QUALIFICATION.md.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = {
    'deploy/postgrest/test_api.py': 'isolated PostgREST integration',
    'deploy/timescaledb/test_runtime.py': 'isolated SQL integration',
    'tools/test_live_pty.py': 'compiled binary and synthetic serial fixture',
}

def main():
    os.umask(0o077)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    paths = sorted(p.relative_to(ROOT).as_posix() for folder in ('tools','deploy','tests') for p in (ROOT/folder).rglob('test_*.py') if not p.is_symlink() and '__pycache__' not in p.parts)
    if len(paths)!=len(set(paths)) or not set(INTEGRATION)<=set(paths):
        raise RuntimeError('invalid test inventory')
    failures = 0
    for path in paths:
        if path in INTEGRATION:
            print('INTEGRATION_REQUIRED '+path+' '+INTEGRATION[path],flush=True)
            continue
        p = Path(path)
        try:
            r = subprocess.run([sys.executable,'-m','unittest','discover','-v','-s',str(p.parent),'-p',p.name],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
            raw,rc = r.stdout,r.returncode
        except subprocess.TimeoutExpired as e:
            raw,rc = (e.stdout or b'')+b'\nTimeoutError\n',124
        output = raw.decode(errors='replace')
        print('=== '+path+' ===\n'+output,flush=True)
        counts = re.findall(r'Ran (\d+) tests?',output)
        count = int(counts[-1]) if counts else 0
        skips = re.findall(r'skipped=(\d+)',output)
        skipped = int(skips[-1]) if skips else 0
        ok = rc==0 and count>0 and skipped==0
        failures += not ok
        print('UNIT_RESULT '+json.dumps({'path':path,'rc':rc,'tests_run':count,'skipped':skipped,'status':'PASS' if ok else 'FAIL'},sort_keys=True),flush=True)
    print('UNIT_SUITE='+('PASS' if not failures else 'FAIL'),flush=True)
    return 0 if not failures else 2

if __name__=='__main__':
    sys.exit(main())
