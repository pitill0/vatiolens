#!/usr/bin/env python3
"""Validate the maintained documentation surface without network access."""
from pathlib import Path
import re
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]
paths = [root / n for n in ('README.md', 'ROADMAP.md', 'CHANGELOG.md', 'CONTRIBUTING.md')]
paths += sorted((root / 'docs').glob('*.md'))
paths += sorted((root / 'docs/decisions').glob('001[1-5]-*.md'))
paths += [root / 'deploy/grafana-sql/cutover.md', root / 'deploy/grafana-sql/README.md']
paths += [root / 'deploy/standalone-sql/README.md', root / 'deploy/standalone-sql/demo.md', root / 'deploy/edge/README.md']
paths += [root / 'deploy/external-sql/README.md', root / 'deploy/timescaledb/lifecycle/README.md', root / 'deploy/timescaledb/lifecycle/recovery.md', root / 'deploy/timescaledb/lifecycle/retention.md', root / 'deploy/timescaledb/lifecycle/monitoring.md', root / 'deploy/timescaledb/lifecycle/monitor-security.md', root / 'deploy/timescaledb/lifecycle/operations.md']
paths += [root / 'deploy/timescaledb/README.md', root / 'deploy/postgrest/README.md', root / 'deploy/crux-inverter-oci/README.md']
count = 0
for path in paths:
    text = path.read_text(encoding='utf-8')
    for link in re.findall(r'\]\(([^)\s]+)\)', text) + re.findall(r'<img\s+src="([^"]+)"', text):
        if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', link) or link.startswith('#'):
            continue
        target = (path.parent / link.split('#', 1)[0]).resolve()
        assert target.is_relative_to(root) and target.exists(), f'{path.relative_to(root)}: broken local link {link}'
        count += 1
    assert not re.search(r'(?m)^<<<<<<< |^>>>>>>> ', text), path
svg = root / 'assets/architecture/data-paths.svg'
assert ET.parse(svg).getroot().tag == '{http://www.w3.org/2000/svg}svg'
contract = (root / 'internal/storage/timescale/contract.go').read_text()
telemetry = (root / 'docs/telemetry.md').read_text()
for family, expected in [('grid', 14), ('inverter', 22)]:
    block = contract.split(f'var {family}Fields = []field{{', 1)[1].split('\n}', 1)[0]
    names = re.findall(r'\{"([^"]+)",', block)
    assert len(names) == expected and all(f'`{name}`' in telemetry for name in names), family
api = (root / 'docs/api.md').read_text()
sql = (root / 'deploy/postgrest/migrations/002.sql').read_text()
for kind, name in re.findall(r'CREATE OR REPLACE (VIEW|FUNCTION) api_v1\.([a-z_]+)', sql):
    endpoint = ('/rpc/' if kind == 'FUNCTION' else '/') + name
    assert f'`{endpoint}`' in api, endpoint
print(f'DOCUMENTATION_GATE=PASS documents={len(paths)} local_links={count} fields=36 endpoints=7')
