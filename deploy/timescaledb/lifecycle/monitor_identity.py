#!/usr/bin/env python3
"""Explicit Apache monitoring role setup and authenticated loopback SQL client."""
import argparse
import os
from pathlib import Path
import re
import stat
import sys

import backup as b

HERE=Path(__file__).resolve().parent
ROLE='vatiolens_monitor'
# No password in Docker arguments, persistent container environment or command output.
# Shell reads exactly one line; psql consumes the remaining SQL via stdin.
LOGIN='IFS= read -r PGPASSWORD || exit 2; export PGPASSWORD; export PGPASSFILE=/dev/null PGCONNECT_TIMEOUT=5 PGSSLMODE=disable; exec psql -X -w -qAt -h 127.0.0.1 -p 5432 -U vatiolens_monitor -d vatiolens -v ON_ERROR_STOP=1 -v VERBOSITY=verbose -f -'


def private_text(path, limit=4096):
    p=Path(path).absolute()
    b.need(p.resolve()==p and not p.is_symlink(),'private file must not traverse symlinks')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        s=os.fstat(fd)
        b.need(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600 and 0<s.st_size<=limit,'private file must be owned, regular, 0600 and bounded')
        with os.fdopen(fd,'rb',closefd=False) as f:raw=f.read(limit+1)
        b.need(len(raw)<=limit,'private file exceeds limit')
        return raw.decode('utf-8').strip()
    finally:os.close(fd)


def password(path):
    value=private_text(path,65)
    b.need(re.fullmatch(r'[0-9a-f]{64}',value) is not None,'expected 32-byte hex secret')
    return value


def role_sql(secret):
    b.need(re.fullmatch(r'[0-9a-f]{64}',secret) is not None,'invalid role secret')
    return "\\set monitor_password '"+secret+"'\nBEGIN;\n"+(HERE/'monitor_role.sql').read_text()+(HERE/'monitor_oss_grants.sql').read_text()+"\nCOMMIT;\n"


def install(db, path):
    db.sql(role_sql(password(path)))


class MonitorDB(b.DB):
    """SQL restricted login; Docker metadata/df still requires trusted host access."""
    def __init__(self,container,log,secret_file,sudo=False):
        super().__init__(container,log,sudo)
        self.secret_file=Path(secret_file)
        password(self.secret_file)
    def psql_args(self):
        raise RuntimeError('administrative snapshot not available to monitor identity')
    def sql(self,text,timeout=240):
        raw=(password(self.secret_file)+'\n'+text+'\n').encode()
        return self.exec('sh','-c',LOGIN,data=raw,timeout=min(timeout,30)).decode().strip()
    def data_directory(self):
        return self.exec('sh','-c','printf "%s\\n" "$PGDATA"',timeout=10).decode().strip()


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--install',action='store_true',required=True);p.add_argument('--container',required=True);p.add_argument('--password-file',type=Path,required=True);p.add_argument('--log-dir',type=Path,required=True);p.add_argument('--sudo',action='store_true');a=p.parse_args()
    try:
        install(b.DB(a.container,b.private_dir(a.log_dir)/'monitor-role-private.log',a.sudo),a.password_file)
        print('MONITOR_ROLE_INSTALL=PASS')
    except Exception as e:
        print('MONITOR_ROLE_INSTALL=FAIL '+type(e).__name__,file=sys.stderr);return 1
    return 0

if __name__=='__main__':sys.exit(main())
