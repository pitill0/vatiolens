"""Generate synthetic-only configuration from the canonical standalone assets."""
import json
import os
from pathlib import Path

SOURCES = {'grid': 'demo-grid-01', 'inverter': 'demo-inverter-01'}
PHYSICAL = {'grid': 'grid-meter-01', 'inverter': 'inverter-01'}
META = {31: ('candidate-only', 'model-only', 'Model only'),
        32: ('experimental', 'synthetic', 'Synthetic'),
        35: ('cooperative-live', 'synthetic-model', 'Synthetic model'),
        36: ('unverified', 'synthetic-import-positive', 'Synthetic convention')}


def replace_sources(text):
    for key in SOURCES:
        text = text.replace(PHYSICAL[key], SOURCES[key])
    return text


def dashboard(raw):
    obj = json.loads(raw)
    obj['title'] = 'VatioLens DEMO — Synthetic energy (TimescaleDB)'
    obj['description'] = 'SYNTHETIC MODEL ONLY. No physical measurements. Daily counters refer to simulated time, not measured local-day totals.'
    obj['tags'] = list(dict.fromkeys(obj['tags'] + ['synthetic', 'demo']))
    count = 0
    for p in obj['panels']:
        p['description'] = 'Synthetic model, not a physical measurement. ' + p.get('description', '')
        if p['id'] in range(11, 17):
            p['title'] = 'Simulated day · ' + p['title']
            p['description'] = 'Synthetic cumulative counter since simulated midnight; the replay timestamp is not the model clock.'
        for t in p.get('targets', []):
            sql = t['rawSql']
            if sum(sql.count(s) for s in PHYSICAL.values()) != 1:
                raise RuntimeError('unexpected source predicate in canonical dashboard')
            t['rawSql'] = replace_sources(sql)
            count += 1
            if p['id'] in META:
                old, new, label = META[p['id']]
                if t['rawSql'].count("'" + old + "'") != 1:
                    raise RuntimeError('unexpected canonical metadata predicate')
                t['rawSql'] = t['rawSql'].replace("'" + old + "'", "'" + new + "'")
                p['fieldConfig']['defaults']['mappings'][0]['options']['1']['text'] = label
                p['description'] = 'Synthetic metadata: ' + new + '. Not evidence of physical acquisition or calibration.'
    if count != 35:
        raise RuntimeError('unexpected canonical dashboard target count')
    return json.dumps(obj, indent=2, ensure_ascii=False) + '\n'


def generated(here):
    base = (here/'compose.yaml').read_text()
    substitutions = {'./mosquitto.acl:/mosquitto/config/vatiolens.acl:ro': './.demo/mosquitto.acl:/mosquitto/config/vatiolens.acl:ro',
                     '../grafana-sql/energy.json:/var/lib/vatiolens/dashboards/energy.json:ro': './.demo/energy.json:/var/lib/vatiolens/dashboards/energy.json:ro',
                     '../grafana-sql/grid.json:/var/lib/vatiolens/dashboards/grid.json:ro': './.demo/grid.json:/var/lib/vatiolens/dashboards/grid.json:ro'}
    for old, new in substitutions.items():
        if base.count(old) != 1:
            raise RuntimeError('canonical Compose mount changed')
        base = base.replace(old, new)
    acl = (here/'mosquitto.acl').read_text()
    for source in PHYSICAL.values():
        if acl.count(source) != 2:
            raise RuntimeError('canonical ACL source changed')
    grid = json.loads((here/'../grafana-sql/grid.json').read_text())
    grid['title'] = 'VatioLens DEMO — Synthetic grid diagnostics (TimescaleDB)'
    grid['description'] = 'Synthetic model only; not a physical measurement.'
    grid['tags'] += ['synthetic', 'demo']
    for panel in grid['panels']:
        panel['description'] = 'Synthetic data only. ' + panel.get('description', '')
        for target in panel['targets']:
            if target['rawSql'].count("'grid-meter-01'") != 1:
                raise RuntimeError('unexpected grid diagnostics source predicate')
            target['rawSql'] = replace_sources(target['rawSql'])
    return {here/'.demo-compose.yaml': base,
            here/'.demo/grid.json': json.dumps(grid, indent=2, ensure_ascii=False)+'\n',
            here/'.demo/mosquitto.acl': replace_sources(acl),
            here/'.demo/energy.json': dashboard((here/'../grafana-sql/energy.json').read_text())}


def prepare(here):
    assets = generated(here)
    d = here/'.demo'
    if d.is_symlink() or (d.exists() and not d.is_dir()):
        raise RuntimeError('unsafe demo asset directory')
    d.mkdir(mode=0o755, exist_ok=True)
    # Validate all existing files before creating any missing ones. Changed source
    # requires a fresh workspace, never silently change a running demo's binds.
    for path, content in assets.items():
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.read_text() != content)):
            raise RuntimeError('demo assets diverged; use a fresh checkout')
    for path, content in assets.items():
        if not path.exists():
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o644)
            with os.fdopen(fd, 'w') as f:
                f.write(content)
                os.fchmod(f.fileno(), 0o644)
        else:
            path.chmod(0o644)
    print('DEMO_ASSETS=PASS', flush=True)
