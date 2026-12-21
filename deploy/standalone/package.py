#!/usr/bin/env python3
"""Package only public standalone distribution files, with explicit archive modes."""
import gzip
import os
from pathlib import Path
import sys
import tarfile

ROOT = Path(__file__).resolve().parent
FILES = ['.gitignore', 'README.md', 'bootstrap.sh', 'compose.yaml', 'dashboards/energy.json', 'dashboards/grid.json', 'grafana/dashboards/vatiolens.yaml', 'grafana/datasources/vatiolens.yaml', 'inverter-smoke.sh', 'mosquitto.acl', 'mosquitto.conf', 'mqtt_probe.py', 'package.py', 'smoke.sh', 'telegraf.conf']
EXECUTABLE = {'bootstrap.sh', 'smoke.sh', 'inverter-smoke.sh', 'package.py'}


def main():
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python3 package.py /absolute/path/candidate.tar.gz')
    output = Path(sys.argv[1]).absolute()
    if output.resolve().is_relative_to(ROOT):
        raise SystemExit('Output must be outside the standalone directory')
    for name in FILES:
        source = ROOT / name
        if not source.is_file() or source.is_symlink() or source.resolve() != source:
            raise SystemExit('Invalid distribution file: ' + name)
    dirs = {'deploy', 'deploy/standalone'}
    for name in FILES:
        dirs.update('deploy/standalone/' + str(p) for p in Path(name).parents if str(p) != '.')
    # The enclosing file stays private even though public members are readable.
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as raw, gzip.GzipFile(filename='', fileobj=raw, mode='wb', mtime=0) as gz, tarfile.open(fileobj=gz, mode='w') as archive:
            for name in sorted(dirs):
                info = tarfile.TarInfo(name)
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                archive.addfile(info)
            for name in FILES:
                source = ROOT / name
                info = tarfile.TarInfo('deploy/standalone/' + name)
                info.mode = 0o755 if name in EXECUTABLE else 0o644
                with source.open('rb') as stream:
                    info.size = os.fstat(stream.fileno()).st_size
                    archive.addfile(info, stream)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


if __name__ == '__main__':
    main()
