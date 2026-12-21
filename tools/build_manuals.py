#!/usr/bin/env python3
"""Build the five qualification manuals from an explicit Git object, offline."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DOCS = {
    'reference': ('01', 'Reference Manual', 'Research, architecture and experimental evidence'),
    'user': ('02', 'User Guide', 'Understanding energy observations and their quality'),
    'administrator': ('03', 'Administrator Guide', 'Deployment, security, operations and recovery'),
    'developer': ('04', 'Developer Guide', 'Source architecture, contracts and extension points'),
    'deployment': ('05', 'Deployment Guide', 'Installation, deployment profiles and verification'),
}
STYLE = 'docs/manuals/style.tex'
# Native FancyVerb list framing: shade each literal line, without the outer
# framed page-splitting vbox that can overflow near page boundaries.
CODE_STYLE = r'''
\usepackage{fvextra}
\definecolor{VLCodeBackground}{RGB}{242,244,246}
\RecustomVerbatimEnvironment{verbatim}{Verbatim}{fontsize=\small,breaklines=true,breakanywhere=true,breaksymbolleft={},breaksymbolright={},tabsize=4,frame=single,framesep=6pt,framerule=0pt,rulecolor=\color{VLCodeBackground},fillcolor=\color{VLCodeBackground},highlightcolor=VLCodeBackground}
\renewcommand{\FancyVerbHighlightLine}[1]{\FancyVerbHighlightLineSingle{#1}}
'''
# Keep reference diagrams and user screenshots at their narrative position.
# Other guides retain the existing float policy pending visual review.
USER_FIGURE_STYLE = r'''
\usepackage{float}
\floatplacement{figure}{H}
'''

# Scope compact spacing to the contents, preserving body size and entries.
TOC_STYLE = r"""
\makeatletter
\renewcommand{\tableofcontents}{%
  \begingroup
  \setlength{\parskip}{0pt}%
  \linespread{0.92}\selectfont%
  \renewcommand*\l@subsection{\@dottedtocline{2}{1.5em}{3.1em}}%
  \VLOriginalTOC
  \endgroup
  \clearpage}
\makeatother
"""

def screenshot_markup(key):
    caption, width = SCREENSHOTS[key]
    return f'![{caption}]({key}.png){{width={width}% height=75%}}'

def mobile_pair_markup():
    # Two inline images in one paragraph: no independent float queue.
    return ' '.join(f'![{SCREENSHOTS[key][0]}]({key}.png){{width=44% height=45%}}'
                    for key in ('mobile-flow', 'mobile-counters'))

CONTRACT = 'internal/storage/timescale/contract.go'
TELEMETRY = 'docs/telemetry.md'
API_DOC = 'docs/api.md'
API_SQL = 'deploy/postgrest/migrations/002.sql'
# Exact, individually reviewed public listing revisions. A changed source must
# be reviewed again before its contents can enter a PDF.
LISTINGS = {
    'monitor-role': ('deploy/timescaledb/lifecycle/monitor_role.sql', '3ae8b6667fa6f0e5ded27a75e234754d061af6870668661ed93f6ded2dcdc69b'),
    'sql-backup-helper': ('deploy/timescaledb/backup.sh', '014e7793168ef7c8a099e494c3b317589743e09ca8ab5b6ba4a780ed0f67051a'),
    'external-sql-compose': ('deploy/external-sql/compose.yaml', 'fde6f4c99aeaea6896ceeddef25952a6216c613c21306673e33afcd261dce3f3'),
    'external-sql-tls': ('deploy/external-sql/compose.tls.yaml', '7362477f519b4b3f7f3e3e9347c162aa0c4375412c8e82f77c064b5348822398'),
    'grid-tls': ('deploy/edge/compose.grid.tls.yaml', '55d39d30328e2345d31bb072462ef43eca922059dc413236f4dcd3bad74452ff'),
    'inverter-tls': ('deploy/edge/compose.inverter.tls.yaml', '4f582b4c8e127f94d81af35231aa29821cd570ee97772d22408298f91d232e41'),
    'postgrest-compose': ('deploy/postgrest/compose.yaml', '2971e72b66a4ff2ab9447dfa8697ae97824dc725b2c63d750e03c8ed3f56c1dc'),
    'web-compose': ('deploy/web/compose.yaml', '2f3e2a10f735507012e0f5942bd4bdea639e5eb5b819f545292ee0fb854c9e6a'),
    'web-dockerfile': ('deploy/web/Dockerfile', 'ee6695ff2707065b233471b9fb830d0e5d3270e182fde026020214b06273d6b5'),
    'grafana-datasource': ('deploy/standalone-sql/grafana/datasource.yaml', '471edcd1ae89b83e0f74cf2ad1ff9ff4477ba13afd2727d9bd30c7d96bf85f2a'),
    'grafana-dashboard': ('deploy/standalone-sql/grafana/dashboard.yaml', '6dd9c548b5ffba9e161e1b5a3435a3df88f662b7c4216fb0442eee341b60dc96'),
    'edge-dockerfile': ('deploy/edge/Dockerfile', '3b70ba5266b9b4593c8476b6f09ddd826e117c402fc41c64207c72d8d26ac3f9'),
    'standalone-mqtt': ('deploy/standalone-sql/mosquitto.conf', 'de277d565803c971957a6075f5bd597ba940579367aaa07f23fd793f8cb24956'),
    'standalone-compose': ('deploy/standalone-sql/compose.yaml', '323208646423ad5c1c40f754a33e74750d1110ebb34cc536604aa0b6b3ff3ab3'),
    'standalone-acl': ('deploy/standalone-sql/mosquitto.acl', 'ade34ea415d36d1c80a99056ee3d22e92e02f7fb728d88a9f987df793f1e0a79'),
    'sql-ingestor-dockerfile': ('deploy/timescaledb/Dockerfile', 'd41658ffc3a2529590e99a37349616bd7c11f0ebf74e759cb85887d2e389836e'),
    'edge-grid-env': ('deploy/edge/grid.env.example', '3d13a0e36f17e651eaacd95fb9945916d7ca26c27cb833b1ee74e0e6978c27f2'),
    'edge-inverter-env': ('deploy/edge/inverter.env.example', 'd273c14ab6774114bf31740c8724864eecd6359e0743c8ca7d16d0ce723bf0f0'),
    'edge-compose-grid': ('deploy/edge/compose.grid.yaml', '2b0e970d9ef89314a1aa0762d3502666d5fb8cacd5315b494daacb038eba6111'),
    'edge-compose-inverter': ('deploy/edge/compose.inverter.yaml', 'db7d474acca9bb378b4018a7703ba4da3c7e88153ed30f7bf044197f8d52e645'),
    'edge-grid-spool': ('deploy/edge/compose.grid.spool.yaml', 'eb75ec3cd2748e933e2676cf6d1903523b48e9f394e3f8196e73d85c0339849c'),
    'edge-inverter-spool': ('deploy/edge/compose.inverter.spool.yaml', 'c541d85bd45184076145c7766d60c96d1d37c6f6560e259ece1c1db20b760edf'),
    'edge-grid-unit': ('deploy/edge/systemd/vatiolens-grid.service', '6b82a64ef330ef7bb90b5b656b5ac314b698248e246d9618cbc2e0253aa6e4ad'),
    'edge-inverter-unit': ('deploy/edge/systemd/vatiolens-inverter.service', '2b87f250fc1b0cbcc1acf57979cfbcda05eed2b75f28af35c1ca3a188620e112'),
    'crux-oci-conf': ('deploy/crux-inverter-oci/inverter-oci.conf.dist', 'b2fe504c3cf3a0bca2ea28df0f2756c36b8dc2c46b2093059d8cc6c2eae9f852'),
    'crux-oci-env': ('deploy/crux-inverter-oci/inverter-oci.env.dist', '432c94db9ddf7c28cdc61282a21a8934b0dd99a257a0f2cef52dbfa3f6c90350'),
}
LOGO = 'assets/branding/vatiolens-logo.png'
ARCH = 'assets/architecture/data-paths.svg'
DIAGRAMS = {
    'topology-standalone': 'Single host — proposed integrated installation. Shared failure domain; independent clean-host acceptance required.',
    'topology-distributed': 'Distributed Edge — reference architecture. Dated field evidence; complete physical and operational acceptance remains open.',
    'topology-external': 'External infrastructure — integration profile. External service ownership and strict transport acceptance are separate gates.',
    'topology-isolated': 'Isolated site — proposed offline operation. Pre-stage artifacts, local time and trust material; verify disconnected recovery.',
    'topology-industrial': 'Industrial / PV — proposed multi-source design. Capacity, device compatibility and cross-source semantics require qualification.',
    'delivery-boundaries': 'Delivery confirmation boundaries; see the adjacent table for guarantees.',
    'energy-example': 'Synthetic example: solar 3000 W supplies home 1000 W, battery 1500 W and grid export 500 W.',
    'recovery-sequence': 'Isolated recovery: backup, destination, restore, reconcile, read checks and outcome.',
    'observation-lifecycle': 'Observation lifecycle from acquisition through persistence, restricted reads and presentation.',
}
DIAGRAM_PATHS = {key: f'assets/architecture/{key}.svg' for key in DIAGRAMS}
SCREENSHOTS = {'overview-light': ('Synthetic Overview in light theme. Candidate flow is not certified.', 90), 'overview-dark': ('Synthetic Overview in dark theme. The same observations are shown.', 90), 'history-24h': ('Synthetic 24-hour history; gaps are not zero.', 98), 'daily-counters': ('Synthetic last observed counters; provisional, not finalized energy.', 95), 'diagnostics': ('Synthetic Diagnostics excerpt: freshness, interpretation and quality.', 98), 'mobile-flow': ('Synthetic mobile Overview: candidate flow and source freshness.', 42), 'mobile-counters': ('Synthetic mobile Overview: provisional daily counters.', 42), 'degraded-grid': ('Synthetic Grid source failure; unavailable values are not zero.', 60)}
SCREENSHOT_PATHS = {key: f'assets/manuals/web/{key}.png' for key in SCREENSHOTS}
ALLOWED = {*SCREENSHOT_PATHS.values(), *DIAGRAM_PATHS.values(), STYLE, CONTRACT, TELEMETRY, API_DOC, API_SQL, *(path for path, _ in LISTINGS.values()), LOGO, ARCH,
           *(f'docs/manuals/chapters/{name}.md' for name in DOCS)}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(*args):
    return sp.check_output(['git', '-c', f'safe.directory={ROOT}', '-C', str(ROOT), *args])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source(tree, path):
    require(path in ALLOWED, f'not allowlisted: {path}')
    entry = git('ls-tree', tree, '--', path).decode().strip()
    require(bool(re.fullmatch(r'100(?:644|755) blob [0-9a-f]{40,64}\t' + re.escape(path), entry)),
            f'not an ordinary tracked file: {path}')
    return git('show', f'{tree}:{path}')


def markdown_rows(text):
    result = {}
    for key, rest in re.findall(r'^\| `([^`]+)` \| (.+) \|\s*$', text, re.M):
        require(key not in result, f'duplicate documentation row: {key}')
        result[key] = [cell.strip() for cell in rest.split(' | ')]
    return result


def telemetry_tables(contract, prose):
    tables = {}
    for family, count in [('grid', 14), ('inverter', 22)]:
        blocks = re.findall(r'var ' + family + r'Fields = \[\]field\{(.*?)\n\}', contract, re.S)
        require(len(blocks) == 1, f'ambiguous {family} contract')
        fields = re.findall(r'\{"([a-z0-9_]+)", \'([fis])\', (true|false)\}', blocks[0])
        require(len(fields) == count and len({f[0] for f in fields}) == count, f'{family} field drift')
        # Shared field names occur in separate Markdown sections.
        section = prose.split(f'## {family.title()} fields\n', 1)
        require(len(section) == 2, f'missing {family} documentation')
        rows = markdown_rows(section[1].split('\n## ', 1)[0])
        require(set(rows) == {f[0] for f in fields}, f'{family} documentation drift')
        out = ['| Field | Type | Meaning |', '|--------------------------------------------|--------------------|------------------------------------|']
        for name, kind, nullable in fields:
            typ = {'f': 'number', 'i': 'integer', 's': 'text'}[kind] + (' or NULL' if nullable == 'true' else '')
            require(len(rows[name]) == 2 and rows[name][0] == typ, f'type mismatch: {name}')
            out.append(f'| `{name}` | {typ} | {rows[name][1]} |')
        tables[family] = '\n'.join(out)
    return tables


def api_table(sql, prose):
    endpoints = [('/rpc/' if kind == 'FUNCTION' else '/') + name for kind, name in
                 re.findall(r'CREATE OR REPLACE (VIEW|FUNCTION) api_v1\.([a-z_]+)', sql)]
    rows = markdown_rows(prose)
    require(len(endpoints) == len(set(endpoints)) == 7 and set(rows) == set(endpoints), 'API contract drift')
    require(all(len(v) == 1 for v in rows.values()), 'API description format')
    return '\n'.join(['| GET path | Meaning |', '|------------------------------------------|----------------------------------------------------------|'] + [f'| `{name}` | {rows[name][0]} |' for name in endpoints])


def configuration_listing(key, data):
    path, approved = LISTINGS[key]
    raw = data[path]
    require(sha(raw) == approved, f'configuration listing requires review: {path}')
    body = raw.decode('utf-8')
    require(0 < len(raw) <= 65536 and body.endswith('\n') and not body.endswith('\n\n'),
            f'unsupported listing size or terminal newline: {path}')
    require(all(c.isprintable() or c in '\n\t' for c in body),
            f'unsupported control character: {path}')
    # Fence longer than any run in the source; do not strip source whitespace.
    fence = '`' * max(3, 1 + max((len(m) for m in re.findall(r'`+', body)), default=0))
    return f'Source: `{path}` (complete versioned file)\n\n{fence}text\n{body}{fence}'


def configuration_reference(key, data):
    # Keep the exact source approval gate even though files are no longer printed.
    configuration_listing(key, data)
    path, _ = LISTINGS[key]
    return f'Use the complete versioned file `{path}` from this source revision.'


def expand(text, replacements, listings=None):
    # Resolve only original chapter tokens. Literal listing bytes are never
    # interpreted as nested template syntax or Markdown outside their fence.
    listings = {} if listings is None else listings
    pattern = r'\{\{([^{}\n]+)\}\}'
    remaining = re.sub(pattern, '', text)
    require('{{' not in remaining and '}}' not in remaining, 'unresolved inclusion')
    def replace(match):
        key = match[1]
        if key.startswith('listing:'):
            require(re.fullmatch(r'listing:[a-z0-9-]+', key) is not None, 'invalid listing key')
            require(match.start() == 0 or text[:match.start()].endswith('\n\n'), 'listing must be a standalone block')
            require(match.end() == len(text) or text[match.end():].startswith('\n\n') or text[match.end():] == '\n', 'listing must be a standalone block')
            return listings[key]
        value = replacements[key]
        require('{{' not in value and '}}' not in value, 'unresolved inclusion')
        return value
    return re.sub(pattern, replace, text)


def validate_ast(document):
    nodes = []
    def walk(value):
        if isinstance(value, dict):
            if 't' in value:
                nodes.append(value)
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    walk(document)
    ids = {n['c'][1][0] for n in nodes if n['t'] == 'Header'}
    for node in nodes:
        kind = node['t']
        if kind == 'Image':
            require(node['c'][-1][0] in {'architecture.pdf', *(key + '.pdf' for key in DIAGRAMS), *(key + '.png' for key in SCREENSHOTS)}, 'unapproved image target')
        elif kind == 'Link':
            target = node['c'][-1][0]
            require(target.startswith('#') and target[1:] in ids, 'unapproved or unresolved link')
        elif kind in ('RawInline', 'RawBlock'):
            raise ValueError('raw markup is not allowed in qualification chapters')


def listing_chunks(lines):
    """Partition literal lines; rebalance a singleton tail if both panels fit."""
    def weight(line):
        return max(1, (len(line.expandtabs(4)) + 59) // 60)

    def cost(part):
        return sum(map(weight, part))

    chunks, chunk, used = [], [], 0
    for line in lines:
        w = weight(line)
        if chunk and (len(chunk) >= 18 or used + w > 24):
            chunks.append(chunk)
            chunk, used = [], 0
        chunk.append(line)
        used += w
    if chunk:
        chunks.append(chunk)
    if len(chunks) > 1 and len(chunks[-1]) == 1:
        combined = chunks[-2] + chunks[-1]
        # Never increase either existing panel budget or change line order.
        options = [(combined[:n], combined[n:]) for n in range(2, len(combined) - 1)
                   if max(n, len(combined) - n) <= 18
                   and max(cost(combined[:n]), cost(combined[n:])) <= 24]
        if options:
            chunks[-2:] = min(options, key=lambda pair: (abs(cost(pair[0]) - cost(pair[1])),
                                                          abs(len(pair[0]) - len(pair[1]))))
    return chunks


def paginate_listings(document, data):
    """After validating the author AST, add only generator-owned layout markup.

    Use bounded, indivisible panels with explicit source line ranges. The
    original code block is partitioned, not reinterpreted as Markdown or TeX.
    """
    expected = {path: data[path].decode('utf-8')[:-1] for path, _ in LISTINGS.values()}
    blocks = document['blocks']
    out, seen = [], set()
    i = 0
    while i < len(blocks):
        block = blocks[i]
        items = block.get('c', []) if block['t'] == 'Para' else []
        path = (items[2]['c'][1] if len(items) == 9 and
                items[0] == {'t': 'Str', 'c': 'Source:'} and
                items[2]['t'] == 'Code' and
                [item.get('c') for item in items[4::2]] == ['(complete', 'versioned', 'file)']
                else None)
        if path not in expected:
            out.append(block)
            i += 1
            continue
        require(path not in seen and i + 1 < len(blocks), f'duplicate or missing listing: {path}')
        code = blocks[i + 1]
        require(code['t'] == 'CodeBlock' and code['c'][1] == expected[path], f'listing AST drift: {path}')
        seen.add(path)
        lines = code['c'][1].split('\n')
        chunks = listing_chunks(lines)
        start = 1
        for n, part in enumerate(chunks, 1):
            end = start + len(part) - 1
            label = {'t': 'Para', 'c': [
                {'t': 'Str', 'c': 'Source:'}, {'t': 'Space'}, items[2], {'t': 'Space'},
                {'t': 'Str', 'c': f'(lines {start}–{end} of {len(lines)}; part {n}/{len(chunks)})'}]}
            out.extend([
                {'t': 'RawBlock', 'c': ['latex', r'\par\noindent\begin{minipage}{\linewidth}']},
                label,
                {'t': 'CodeBlock', 'c': [code['c'][0], '\n'.join(part)]},
                {'t': 'RawBlock', 'c': ['latex', r'\end{minipage}\par\medskip']},
            ])
            start = end + 1
        i += 2
    require(seen == set(expected), 'canonical listing inventory drift')
    return {**document, 'blocks': out}


# The package is part of the existing TeX Live latex-extra distribution.
# Reserve a small amount of space before headings and short tables, without
# disabling longtable page splitting or changing the body typography.
LAYOUT_STYLE = r"""
\usepackage{needspace}
"""


def editorial_layout(document, key):
    """Apply generator-owned layout after the original AST has been validated."""
    def raw(text):
        return {'t': 'RawBlock', 'c': ['latex', text]}

    def inline(text):
        return {'t': 'RawInline', 'c': ['latex', text]}

    def table_reserve(block):
        # Short-table estimate only; long tables must remain breakable.
        table = block['c']
        rows = len(table[3][1]) + sum(len(body[2]) + len(body[3]) for body in table[4]) + len(table[5][1])
        return 2 * rows + 3 if 1 <= rows <= 8 else 0

    def reserve(lines):
        return raw(r'\Needspace{' + str(lines) + r'\baselineskip}')

    blocks, out, pairs = document['blocks'], [], 0
    i = 0
    while i < len(blocks):
        block = blocks[i]
        if block['t'] == 'Header':
            # Reserve once for consecutive headings and an adjacent short
            # table. A second reservation after a heading can orphan it.
            end = i
            lines = 0
            while end < len(blocks) and blocks[end]['t'] == 'Header':
                lines += 5 if blocks[end]['c'][0] == 1 else 4
                end += 1
            short = table_reserve(blocks[end]) if end < len(blocks) and blocks[end]['t'] == 'Table' else 0
            # Topology explanations precede a bounded vector figure. Reserve
            # the group before the heading, not after its introductory prose.
            if key == 'reference' and end + 1 < len(blocks):
                prose, figure = blocks[end:end + 2]
                if prose['t'] == 'Para' and figure['t'] in ('Para', 'Figure'):
                    nodes = figure['c'] if figure['t'] == 'Para' else (
                        figure['c'][2][0]['c'] if len(figure['c'][2]) == 1
                        and figure['c'][2][0]['t'] in ('Plain', 'Para') else [])
                    if (len(nodes) == 1 and nodes[0]['t'] == 'Image'
                            and nodes[0]['c'][-1][0].startswith('topology-')):
                        lines = max(lines, 28)
            out.append(reserve(lines + short))
            out.extend(blocks[i:end])
            if short:
                out.append(blocks[end])
                end += 1
            i = end
            continue
        elif block['t'] == 'Table':
            lines = table_reserve(block)
            if lines:
                out.append(reserve(lines))
        elif key == 'user' and block['t'] == 'Para':
            items = block['c']
            targets = [item['c'][-1][0] for item in items if item['t'] == 'Image']
            if targets == ['mobile-flow.png', 'mobile-counters.png']:
                require([item['t'] for item in items] == ['Image', 'Space', 'Image'], 'mobile pair structure drift')
                require(i + 1 < len(blocks) and blocks[i + 1]['t'] == 'Para'
                        and len(blocks[i + 1]['c']) == 1 and blocks[i + 1]['c'][0]['t'] == 'Emph',
                        'mobile pair caption drift')
                # Preserve both original image nodes and the caption. Both
                # top edges share a baseline; the bounded panel keeps the
                # caption attached without introducing a float.
                out.extend([
                    raw(r'\par\noindent\begin{minipage}{\linewidth}\centering'),
                    {'t': 'Para', 'c': [inline(r'\raisebox{-\height}{'), items[0], inline('}'),
                                       items[1], inline(r'\raisebox{-\height}{'), items[2], inline('}')]},
                    blocks[i + 1], raw(r'\end{minipage}\par\medskip')])
                pairs += 1
                i += 2
                continue
        out.append(block)
        i += 1
    if key == 'user':
        require(pairs == 1, 'mobile pair inventory drift')
    return {**document, 'blocks': out}


def run(cmd, cwd, env):
    proc = sp.run(cmd, cwd=cwd, env=env, stdout=sp.PIPE, stderr=sp.STDOUT, text=True, timeout=240)
    require(proc.returncode == 0, f'{cmd[0]} failed: {proc.stdout[-6000:]}')
    return proc.stdout


def publication_style(style, enabled):
    if not enabled:
        return style
    require(style.count('QUALIFICATION DRAFT / NOT A RELEASE DOCUMENT') == 1,
            'distribution cover template mismatch')
    require(style.count('QUALIFICATION DRAFT') == 2,
            'distribution header template mismatch')
    return style.replace('QUALIFICATION DRAFT / NOT A RELEASE DOCUMENT',
                         'SOURCE DOCUMENTATION / DEPLOYMENT QUALIFICATION REQUIRED').replace(
                             'QUALIFICATION DRAFT', 'SOURCE DOCUMENTATION')


def build(ref, candidate, output, publication_docs=False):
    require(not (candidate and publication_docs), "distribution documentation requires a committed revision")
    cover = "DEPLOYMENT QUALIFICATION REQUIRED" if publication_docs else "NOT A RELEASE DOCUMENT"
    require(not output.exists(), 'output must not already exist')
    require(output.parent.is_dir(), 'output parent must exist')
    obj = git('rev-parse', '--verify', '--end-of-options', ref + ('^{tree}' if candidate else '^{commit}')).decode().strip()
    tree = obj if candidate else git('rev-parse', obj + '^{tree}').decode().strip()
    # Ensure the running generator itself matches the selected source tree.
    require(git('show', f'{tree}:tools/build_manuals.py') == Path(__file__).read_bytes(), 'generator revision mismatch')
    data = {path: source(tree, path) for path in sorted(ALLOWED)}
    text = lambda p: data[p].decode('utf-8')
    tables = telemetry_tables(text(CONTRACT), text(TELEMETRY))
    replacements = {f'telemetry:{name}': value for name, value in tables.items()}
    replacements['api'] = api_table(text(API_SQL), text(API_DOC))
    listings = {'listing:' + key: configuration_reference(key, data) for key in LISTINGS}
    replacements['architecture'] = '![Reference SQL-primary data path.](architecture.pdf){width=95%}'
    for key, caption in DIAGRAMS.items():
        width = 72 if key.startswith('topology-') else 95
        replacements['diagram:' + key] = f'![{caption}]({key}.pdf){{width={width}%}}'
    for key in SCREENSHOTS:
        replacements['screenshot:' + key] = screenshot_markup(key)
    replacements['screenshot:mobile-pair'] = mobile_pair_markup()
    env = {k: os.environ[k] for k in ('PATH', 'HOME', 'TMPDIR') if k in os.environ}
    env.update(TZ='UTC', LC_ALL='C.UTF-8')
    if not candidate:
        epoch = git('show', '-s', '--format=%ct', obj).decode().strip()
        env['SOURCE_DATE_EPOCH'] = epoch
        source_date = dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc).date().isoformat()
    else:
        env.pop('SOURCE_DATE_EPOCH', None)
        source_date = None
    with tempfile.TemporaryDirectory(prefix='.vatiolens-docs-', dir=output.parent) as tmp:
        work = Path(tmp)
        publish = work / 'publish'; publish.mkdir()
        (work / 'logo.png').write_bytes(data[LOGO])
        for key, path in SCREENSHOT_PATHS.items():
            (work / (key + '.png')).write_bytes(data[path])
        (work / 'architecture.svg').write_bytes(data[ARCH])
        # Prefer the provisioned vector converter; CairoSVG is a native fallback.
        convert = ['rsvg-convert', '-f', 'pdf', '-o', 'architecture.pdf', 'architecture.svg'] if shutil.which('rsvg-convert') else ['cairosvg', 'architecture.svg', '-f', 'pdf', '-o', 'architecture.pdf']
        run(convert, work, env)
        for key, path in DIAGRAM_PATHS.items():
            (work / (key + '.svg')).write_bytes(data[path])
            command = [arg.replace('architecture.pdf', key + '.pdf').replace('architecture.svg', key + '.svg') for arg in convert]
            run(command, work, env)
        versions = {tool: run([tool, '--version'], work, env).splitlines()[0] for tool in ('pandoc', 'xelatex', convert[0])}
        versions['pdfinfo'] = run(['pdfinfo', '-v'], work, env).splitlines()[0]
        results = []
        for key, (number, title, subtitle) in DOCS.items():
            body = expand(text(f'docs/manuals/chapters/{key}.md'), replacements, listings)
            (work / 'body.md').write_text(body, encoding='utf-8')
            # Values here are fixed editorial strings or a hexadecimal Git ID.
            header = '\n'.join('\\newcommand{\\VL' + macro + '}{' + value + '}' for macro, value in {
                'DocumentTitle': title, 'DocumentNumber': number, 'DocumentSubtitle': subtitle,
                'SourceLabel': 'Candidate tree (not committed)' if candidate else 'Source revision / ' + source_date,
                'SourceID': obj}.items()) + '\n' + publication_style(text(STYLE), publication_docs) + '\n' + CODE_STYLE + TOC_STYLE + LAYOUT_STYLE
            if key in ('reference', 'user'):
                header += USER_FIGURE_STYLE
            (work / 'style.tex').write_text(header, encoding='utf-8')
            metadata = {'title': 'VatioLens - ' + title, 'subject': subtitle, 'keywords': ['VatioLens', 'energy telemetry', 'local-first', 'source documentation' if publication_docs else 'qualification draft'], 'lang': 'en', 'geometry': ['a4paper','margin=24mm','includeheadfoot'], 'fontsize': '11pt', 'colorlinks': True, 'linkcolor': 'VLGold', 'urlcolor': 'VLGold'}
            (work / 'metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
            ast = run(['pandoc', 'body.md', '-f', 'markdown-raw_tex-raw_html', '-t', 'json'], work, env)
            document = json.loads(ast)
            validate_ast(document)
            (work / 'body.json').write_text(json.dumps(editorial_layout(document, key)), encoding='utf-8')
            input_args = ['body.json', '-f', 'json']
            # Generate TeX then keep the actual compiler log for layout validation.
            run(['pandoc', *input_args, '--standalone', '--toc', '--number-sections', '--metadata-file=metadata.json', '--include-in-header=style.tex', '--pdf-engine=xelatex', '--no-highlight', '-o', 'manual.tex'], work, env)
            for _ in range(3):
                run(['xelatex', '-no-shell-escape', '-interaction=nonstopmode', '-halt-on-error', 'manual.tex'], work, env)
            log = (work / 'manual.log').read_text(errors='replace')
            bad = [line for line in log.splitlines() if re.search(r'Overfull \\[hv]box|Missing character:|(?:undefined references|undefined citations)|headheight is too small', line, re.I)]
            require(not bad, f'{key}: layout/reference warnings: {bad[:8]}')
            pdf = publish / ('VatioLens-' + title.replace(' ', '-') + '.pdf')
            shutil.copyfile(work / 'manual.pdf', pdf)
            info = run(['pdfinfo', str(pdf)], work, env)
            pages = int(re.search(r'^Pages:\s+(\d+)', info, re.M).group(1))
            extracted = run(['pdftotext', str(pdf), '-'], work, env)
            require(pages >= 3 and title in extracted and obj in extracted and cover in extracted, f'{key}: PDF identity/content gate')
            results.append({'file': pdf.name, 'pages': pages, 'sha256': sha(pdf.read_bytes())})
            print(f'MANUAL=PASS {pdf.name} pages={pages}', flush=True)
            for path in work.glob('manual.*'):
                path.unlink()
        manifest = {'status':'source-documentation' if publication_docs else 'qualification-draft', 'commit': None if candidate else obj, 'tree':tree, 'source_date_utc':source_date, 'tools':versions, 'source_sha256':{**{p:sha(b) for p,b in data.items()}, 'tools/build_manuals.py':sha(Path(__file__).read_bytes())}, 'documents':results}
        (publish / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True)+'\n')
        files = sorted(publish.iterdir())
        (publish / 'SHA256SUMS').write_text(''.join(f'{sha(p.read_bytes())}  {p.name}\n' for p in files))
        publish.rename(output)
    print(f'MANUAL_SUITE=PASS tree={tree} output={output}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ref', default='HEAD')
    parser.add_argument('--candidate-tree', action='store_true', help='explicitly label a tree-only qualification build')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--publication-docs', action='store_true', help='build distribution documentation from a committed revision; does not authorize publication')
    args = parser.parse_args()
    build(args.ref, args.candidate_tree, args.output.resolve(), args.publication_docs)


if __name__ == '__main__':
    main()
