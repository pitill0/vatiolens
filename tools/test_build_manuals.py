import unittest
import tempfile
from pathlib import Path
import os
import build_manuals as b


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.contract = (b.ROOT / b.CONTRACT).read_text()
        self.telemetry = (b.ROOT / b.TELEMETRY).read_text()
        self.sql = (b.ROOT / b.API_SQL).read_text()
        self.api = (b.ROOT / b.API_DOC).read_text()

    def test_cover_editorial_identity(self):
        style = (b.ROOT / b.STYLE).read_text()
        for text in ('TECHNICAL DOCUMENTATION', 'See your energy. Understand its flow.',
                     'QUALIFICATION DRAFT / NOT A RELEASE DOCUMENT',
                     'Self-hosted, local-first energy telemetry', 'scope-specific'):
            self.assertIn(text, style)
        self.assertNotIn('ENGINE QUALIFICATION', style)

    def test_exact_tables(self):
        tables = b.telemetry_tables(self.contract, self.telemetry)
        self.assertEqual(len(tables['grid'].splitlines()), 16)
        self.assertEqual(len(tables['inverter'].splitlines()), 24)
        self.assertEqual(len(b.api_table(self.sql, self.api).splitlines()), 9)

    def test_type_drift(self):
        with self.assertRaises(ValueError):
            b.telemetry_tables(self.contract, self.telemetry.replace('number or NULL', 'number', 1))

    def test_missing_field(self):
        with self.assertRaises(ValueError):
            b.telemetry_tables(self.contract, self.telemetry.replace('`power_mean_w`', '`different`'))

    def test_duplicate_field(self):
        with self.assertRaises(ValueError):
            b.telemetry_tables(self.contract.replace('power_min_w', 'power_mean_w', 1), self.telemetry)

    def test_missing_endpoint(self):
        with self.assertRaises(ValueError):
            b.api_table(self.sql, self.api.replace('`/grid_latest`', '`/unknown`'))

    def test_token(self):
        self.assertEqual(b.expand('a {{x}} b', {'x':'test'}), 'a test b')
        with self.assertRaises(KeyError):
            b.expand('{{../../.env}}', {})
        with self.assertRaises(ValueError):
            b.expand('{{x}}', {'x':'{{unresolved}}'})

    def test_source_allowlist(self):
        with self.assertRaises(ValueError):
            b.source('HEAD', '.env')

    def test_configuration_listings(self):
        import hashlib
        for key, (path, digest) in b.LISTINGS.items():
            raw = (b.ROOT / path).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
            self.assertIn(path, b.ALLOWED)
            rendered = b.configuration_listing(key, {path: raw})
            self.assertIn(raw.decode(), rendered)
            with self.assertRaises(ValueError):
                b.configuration_listing(key, {path: raw + b'changed'})
        with self.assertRaises(KeyError):
            b.configuration_listing('../../.env', {})

    def test_standalone_appendix_registry(self):
        chapter = (b.ROOT / 'docs/manuals/chapters/administrator.md').read_text()
        for key in ('standalone-mqtt', 'standalone-compose', 'standalone-acl',
                    'sql-ingestor-dockerfile'):
            self.assertIn(key, b.LISTINGS)
            self.assertEqual(chapter.count('{{listing:' + key + '}}'), 1)

    def test_edge_appendix_registry(self):
        chapter = (b.ROOT / 'docs/manuals/chapters/administrator.md').read_text()
        keys = ('edge-grid-env', 'edge-inverter-env', 'edge-compose-grid', 'edge-compose-inverter', 'edge-grid-spool', 'edge-inverter-spool', 'edge-grid-unit', 'edge-inverter-unit', 'crux-oci-conf', 'crux-oci-env')
        for key in keys:
            path, _ = b.LISTINGS[key]
            self.assertEqual(chapter.count('{{listing:' + key + '}}'), 1)
            self.assertIn(path, b.ALLOWED)
            self.assertIn((b.ROOT / path).read_text(),
                          b.configuration_listing(key, {path: (b.ROOT / path).read_bytes()}))

    def test_presentation_appendix_registry(self):
        chapter = (b.ROOT / 'docs/manuals/chapters/administrator.md').read_text()
        for key in ('postgrest-compose', 'web-compose', 'web-dockerfile', 'grafana-datasource', 'grafana-dashboard'):
            path, _ = b.LISTINGS[key]
            self.assertEqual(chapter.count('{{listing:' + key + '}}'), 1)
            self.assertIn(path, b.ALLOWED)
            self.assertIn((b.ROOT / path).read_text(),
                          b.configuration_listing(key, {path: (b.ROOT / path).read_bytes()}))

    def test_external_security_appendix_registry(self):
        chapter = (b.ROOT / 'docs/manuals/chapters/administrator.md').read_text()
        for key in ('external-sql-compose', 'external-sql-tls', 'grid-tls', 'inverter-tls'):
            path, _ = b.LISTINGS[key]
            self.assertEqual(chapter.count('{{listing:' + key + '}}'), 1)
            self.assertIn(path, b.ALLOWED)
            self.assertIn((b.ROOT / path).read_text(),
                          b.configuration_listing(key, {path: (b.ROOT / path).read_bytes()}))

    def test_operations_recovery_appendix_registry(self):
        chapter = (b.ROOT / 'docs/manuals/chapters/administrator.md').read_text()
        for key in ('monitor-role', 'sql-backup-helper'):
            path, _ = b.LISTINGS[key]
            self.assertEqual(chapter.count('{{listing:' + key + '}}'), 1)
            self.assertIn(path, b.ALLOWED)
            self.assertIn((b.ROOT / path).read_text(),
                          b.configuration_listing(key, {path: (b.ROOT / path).read_bytes()}))

    def test_literal_configuration_ast(self):
        import hashlib
        import json
        from unittest.mock import patch
        raw = b'  literal {{unresolved}} ${VALUE} # %\n```\n[link](file:///etc/passwd)\n<iframe>\n'
        path = 'deploy/example.conf'
        with patch.dict(b.LISTINGS, {'test': (path, hashlib.sha256(raw).hexdigest())}):
            listing = b.configuration_listing('test', {path: raw})
        token = '{{listing:test}}'
        rendered = b.expand('Before.\n\n' + token + '\n\nAfter.', {}, {'listing:test': listing})
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / 'body.md').write_text(rendered)
            ast = json.loads(b.run(['pandoc', 'body.md', '-f', 'markdown-raw_tex-raw_html', '-t', 'json'], work, os.environ))
        b.validate_ast(ast)
        blocks = [n for n in ast['blocks'] if n['t'] == 'CodeBlock']
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]['c'][1], raw.decode()[:-1])
        for invalid in ('prefix ' + token, token + ' suffix', '{{listing:../../.env}}'):
            with self.assertRaises(ValueError):
                b.expand(invalid, {}, {'listing:test': listing})
        with self.assertRaises(KeyError):
            b.expand('{{listing:unknown}}', {}, {})

    def test_canonical_listing_panels(self):
        import json
        data = {path: (b.ROOT / path).read_bytes() for path, _ in b.LISTINGS.values()}
        body = '\n\n'.join(b.configuration_listing(key, data) for key in b.LISTINGS)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / 'body.md').write_text(body)
            ast = json.loads(b.run(['pandoc', 'body.md', '-f', 'markdown-raw_tex-raw_html', '-t', 'json'], work, os.environ))
            b.validate_ast(ast)
            panels = b.paginate_listings(ast, data)['blocks']
            reconstructed = {}
            for i in range(0, len(panels), 4):
                opening, label, code, closing = panels[i:i+4]
                self.assertIn(r'\begin{minipage}', opening['c'][1])
                self.assertIn(r'\end{minipage}', closing['c'][1])
                path = label['c'][2]['c'][1]
                self.assertIn('lines ', label['c'][-1]['c'])
                self.assertLessEqual(len(code['c'][1].split('\n')), 18)
                reconstructed.setdefault(path, []).append(code['c'][1])
            self.assertEqual({p: '\n'.join(parts) + '\n' for p, parts in reconstructed.items()},
                             {p: raw.decode() for p, raw in data.items()})
            (work / 'body.json').write_text(json.dumps({**ast, 'blocks': panels}))
            (work / 'style.tex').write_text(b.CODE_STYLE)
            b.run(['pandoc', 'body.json', '-f', 'json', '-s', '--no-highlight',
                   '-V', 'geometry:a4paper,margin=24mm,includeheadfoot', '-V', 'fontsize:11pt',
                   '--include-in-header=style.tex', '-o', 'manual.tex'], work, os.environ)
            b.run(['xelatex', '-no-shell-escape', '-interaction=nonstopmode', '-halt-on-error', 'manual.tex'], work, os.environ)
            self.assertNotRegex((work / 'manual.log').read_text(errors='replace'), r'Overfull \\[hv]box|Missing character:')

    def test_listing_tail_rebalance(self):
        for path, _ in b.LISTINGS.values():
            lines = (b.ROOT / path).read_text()[:-1].split('\n')
            chunks = b.listing_chunks(lines)
            self.assertEqual([line for chunk in chunks for line in chunk], lines)
            self.assertTrue(all(len(chunk) <= 18 for chunk in chunks))
            self.assertTrue(all(sum(max(1, (len(line.expandtabs(4)) + 59) // 60)
                                    for line in chunk) <= 24 or len(chunk) == 1 for chunk in chunks))
            if len(chunks) > 1:
                self.assertGreater(len(chunks[-1]), 1, path)
        lines = [str(n) for n in range(19)]
        self.assertEqual([len(c) for c in b.listing_chunks(lines)], [9, 10])
        self.assertEqual(b.listing_chunks(['one']), [['one']])

    def test_editorial_layout(self):
        import json, subprocess
        body = '# Heading\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n' + b.mobile_pair_markup() + '\n\n*Caption.*'
        ast = json.loads(subprocess.check_output(['pandoc', '-f', 'markdown-raw_tex-raw_html', '-t', 'json'], input=body, text=True))
        b.validate_ast(ast)
        layout = b.editorial_layout(ast, 'user')
        tex = subprocess.check_output(['pandoc', '-f', 'json', '-t', 'latex'], input=json.dumps(layout), text=True)
        self.assertEqual(tex.count(r'\Needspace{'), 1)
        self.assertIn(r'\Needspace{12\baselineskip}', tex)
        self.assertLess(tex.index(r'\Needspace{'), tex.index(r'\section{'))
        self.assertEqual(tex.count(r'\raisebox{-\height}{'), 2)
        self.assertEqual(tex.count(r'\includegraphics'), 2)
        self.assertIn(r'\begin{minipage}{\linewidth}\centering', tex)
        self.assertLess(tex.index(r'\emph{Caption.}'), tex.index(r'\end{minipage}'))
        self.assertNotIn(r'\begin{figure}', tex)
        self.assertIn(r'\usepackage{needspace}', b.LAYOUT_STYLE)
        # Author-supplied raw TeX remains rejected.
        with self.assertRaises(ValueError):
            b.validate_ast(layout)

    def test_topology_heading_reservation(self):
        import json, subprocess
        body = '### Topology\n\nExplanation.\n\n![Diagram](topology-distributed.pdf){width=72%}'
        ast = json.loads(subprocess.check_output(['pandoc', '-f', 'markdown-raw_tex-raw_html', '-t', 'json'], input=body, text=True))
        b.validate_ast(ast)
        layout = b.editorial_layout(ast, 'reference')
        self.assertEqual(layout['blocks'][0]['c'], ['latex', r'\Needspace{28\baselineskip}'])
        self.assertEqual(layout['blocks'][1:], ast['blocks'])

    def test_ast_link(self):
        b.validate_ast({'blocks':[{'t':'Header','c':[1,['ok',[],[]],[]]}, {'t':'Link','c':[[],[],['#ok','']]}]})
        for path in ('#missing', 'file:///etc/passwd', 'https://example.com'):
            with self.assertRaises(ValueError):
                b.validate_ast({'blocks':[{'t':'Link','c':[[],[],[path,'']]}]})

    def test_code_style_render(self):
        # Exercise the actual offline Pandoc/XeLaTeX path with typed and plain
        # blocks, a long line, literal metacharacters and a multipage listing.
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / 'style.tex').write_text(b.CODE_STYLE)
            body = ('Before.\n\n```sh\necho ' + 'a' * 200 +
                    '\n  literal {x} # %\n```\n\nAfter.\n\n```text\nplain output\n```\n\n' +
                    '```yaml\n' + '  key: value\n' * 100 + '```\n\nEnd.\n')
            (work / 'body.md').write_text(body)
            env = dict(os.environ, TZ='UTC', LC_ALL='C.UTF-8')
            b.run(['pandoc', 'body.md', '-s', '--no-highlight',
                   '--include-in-header=style.tex', '-o', 'manual.tex'], work, env)
            b.run(['xelatex', '-no-shell-escape', '-interaction=nonstopmode',
                   '-halt-on-error', 'manual.tex'], work, env)
            log = (work / 'manual.log').read_text(errors='replace')
            self.assertNotRegex(log, r'Overfull \\[hv]box|Missing character:')
            extracted = b.run(['pdftotext', 'manual.pdf', '-'], work, env)
            for literal in ('literal {x} # %', 'plain output', 'End.'):
                self.assertIn(literal, extracted)
            self.assertEqual(extracted.count('key: value'), 100)

    def test_code_style_page_boundaries(self):
        # Several medium-sized blocks near changing page boundaries. Keep
        # unique literal lines intact and never hide layout warnings.
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / 'style.tex').write_text(b.CODE_STYLE)
            expected = []
            parts = []
            for block, length in enumerate((24, 27, 21, 28, 90, 26)):
                lines = [f'block-{block:02d}-line-{line:03d}' for line in range(length)]
                expected.extend(lines)
                parts.append('Source example.\n\n```text\n' + '\n'.join(lines) + '\n```\n\n')
            (work / 'body.md').write_text(''.join(parts))
            env = dict(os.environ, TZ='UTC', LC_ALL='C.UTF-8')
            b.run(['pandoc', 'body.md', '-s', '--no-highlight',
                   '-V', 'geometry:a4paper,margin=24mm,includeheadfoot',
                   '-V', 'fontsize:11pt', '--include-in-header=style.tex',
                   '-o', 'manual.tex'], work, env)
            b.run(['xelatex', '-no-shell-escape', '-interaction=nonstopmode',
                   '-halt-on-error', 'manual.tex'], work, env)
            self.assertNotRegex((work / 'manual.log').read_text(errors='replace'),
                                r'Overfull \\[hv]box|Missing character:')
            extracted = b.run(['pdftotext', 'manual.pdf', '-'], work, env)
            import re
            self.assertEqual(re.findall(r'block-\d{2}-line-\d{3}', extracted), expected)

    def test_diagram_allowlist(self):
        for key, path in b.DIAGRAM_PATHS.items():
            self.assertIn(path, b.ALLOWED)
            b.validate_ast({'blocks': [{'t': 'Image', 'c': [[], [], [key + '.pdf', '']]}]})
        for target in ('unknown.pdf', '../energy-example.pdf', 'https://example.com/image.pdf'):
            with self.assertRaises(ValueError):
                b.validate_ast({'blocks': [{'t': 'Image', 'c': [[], [], [target, '']]}]})

    def test_topology_diagrams(self):
        import xml.etree.ElementTree as ET
        chapter = (b.ROOT / "docs/manuals/chapters/reference.md").read_text()
        for key in ('topology-standalone', 'topology-distributed', 'topology-external', 'topology-isolated', 'topology-industrial'):
            self.assertEqual(chapter.count("{{diagram:" + key + "}}"), 1)
            path = b.DIAGRAM_PATHS[key]
            self.assertIn(path, b.ALLOWED)
            svg = ET.parse(b.ROOT / path).getroot()
            self.assertEqual(svg.tag, "{http://www.w3.org/2000/svg}svg")
            self.assertIsNotNone(svg.find("{http://www.w3.org/2000/svg}desc"))

    def test_user_figure_layout(self):
        import subprocess
        self.assertIn(r'\floatplacement{figure}{H}', b.USER_FIGURE_STYLE)
        for key, (caption, width) in b.SCREENSHOTS.items():
            markup = b.screenshot_markup(key)
            self.assertEqual(markup, f'![{caption}]({key}.png){{width={width}% height=75%}}')
            tex = subprocess.check_output(['pandoc', '-f', 'markdown', '-t', 'latex'],
                                          input=markup, text=True)
            self.assertIn(r'height=0.75\textheight', tex)
            self.assertIn(r'\caption{', tex)

    def test_toc_layout_scope(self):
        self.assertIn(r'\begingroup', b.TOC_STYLE)
        self.assertIn(r'\setlength{\parskip}{0pt}', b.TOC_STYLE)
        self.assertIn(r'\linespread{0.92}\selectfont', b.TOC_STYLE)
        self.assertLess(b.TOC_STYLE.index(r'\begingroup'), b.TOC_STYLE.index(r'\linespread'))
        self.assertLess(b.TOC_STYLE.index(r'\linespread'), b.TOC_STYLE.index(r'\endgroup'))
        self.assertIn(r'\@dottedtocline{2}{1.5em}{3.1em}', b.TOC_STYLE)
        self.assertIn(r'\VLOriginalTOC', b.TOC_STYLE)
        self.assertLess(b.TOC_STYLE.index(r'\endgroup'), b.TOC_STYLE.index(r'\clearpage'))
        self.assertNotIn('tocdepth', b.TOC_STYLE)

    def test_mobile_pair_layout(self):
        import subprocess, json
        markup = b.mobile_pair_markup()
        self.assertNotIn('\n', markup)
        ast = json.loads(subprocess.check_output(['pandoc', '-f', 'markdown', '-t', 'json'], input=markup, text=True))
        b.validate_ast(ast)
        self.assertEqual(len(ast['blocks']), 1)
        self.assertEqual(ast['blocks'][0]['t'], 'Para')
        tex = subprocess.check_output(['pandoc', '-f', 'markdown', '-t', 'latex'], input=markup, text=True)
        self.assertEqual(tex.count(r'\includegraphics'), 2)
        self.assertNotIn(r'\begin{figure}', tex)
        self.assertEqual(tex.count(r'width=0.44\textwidth'), 2)

    def test_screenshot_allowlist(self):
        for key, path in b.SCREENSHOT_PATHS.items():
            self.assertIn(path, b.ALLOWED)
            b.validate_ast({'blocks': [{'t': 'Image', 'c': [[], [], [key + '.png', '']]}]})
        for target in ('unknown.png', '../overview-light.png', 'https://example.com/image.png', 'originals/overview-light.png'):
            with self.assertRaises(ValueError):
                b.validate_ast({'blocks': [{'t': 'Image', 'c': [[], [], [target, '']]}]})

    def test_ast_image_and_raw(self):
        b.validate_ast({'blocks':[{'t':'Image','c':[[],[],['architecture.pdf','']]}]})
        for node in ({'t':'Image','c':[[],[],['/etc/passwd','']]}, {'t':'RawBlock','c':['tex','x']}):
            with self.assertRaises(ValueError):
                b.validate_ast({'blocks':[node]})


class DeploymentRegistryTests(unittest.TestCase):
    def test_collection_identity(self):
        self.assertEqual(list(b.DOCS), ['reference', 'user', 'administrator', 'developer', 'deployment'])
        self.assertEqual([entry[0] for entry in b.DOCS.values()], ['01', '02', '03', '04', '05'])
        self.assertEqual(b.DOCS['deployment'][1], 'Deployment Guide')
        for key in b.DOCS:
            path = f'docs/manuals/chapters/{key}.md'
            self.assertIn(path, b.ALLOWED)
            self.assertTrue((b.ROOT / path).is_file())

    def test_deployment_walkthrough(self):
        import json
        import subprocess
        chapter = (b.ROOT / 'docs/manuals/chapters/deployment.md').read_text()
        self.assertNotIn('{{listing:', chapter)
        for command in ('python3 demo_sql.py --project vatiolens-demo-example',
                        'python3 bootstrap.py --project vatiolens-home',
                        'SQL_STANDALONE_BOOTSTRAP=PASS', 'DEMO_READY'):
            self.assertIn(command, chapter)
        body = b.expand(chapter, {'screenshot:overview-light': b.screenshot_markup('overview-light')})
        ast = json.loads(subprocess.check_output(
            ['pandoc', '-f', 'markdown-raw_tex-raw_html', '-t', 'json'], input=body, text=True))
        b.validate_ast(ast)
        headings = [' '.join(x['c'] for x in block['c'][2] if x['t'] == 'Str')
                    for block in ast['blocks'] if block['t'] == 'Header' and block['c'][0] == 1]
        self.assertEqual(headings, ['Before you start', 'Try VatioLens',
            'Install your central server', 'Connect your energy meter', 'Connect your inverter',
            'Visualize your energy', 'Verify your installation', 'Maintain your installation',
            'Advanced deployments', 'Optional grid energy analysis'])
        self.assertNotIn('Source: ', body)

    def test_configuration_references(self):
        import hashlib
        from unittest.mock import patch
        raw = b'key: value\n'
        with patch.dict(b.LISTINGS, {'test': ('deploy/example.yaml', hashlib.sha256(raw).hexdigest())}):
            result = b.configuration_reference('test', {'deploy/example.yaml': raw})
            self.assertIn('deploy/example.yaml', result)
            self.assertNotIn(raw.decode(), result)
            self.assertNotIn('```', result)
            with self.assertRaises(ValueError):
                b.configuration_reference('test', {'deploy/example.yaml': raw+b'changed'})

    def test_missing_deployment_source_does_not_publish(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'manuals'
            def fake_source(tree, path):
                if path == 'docs/manuals/chapters/deployment.md':
                    raise ValueError('missing deployment source')
                return b''
            with patch.object(b, 'git', side_effect=[b'a' * 40, Path(b.__file__).read_bytes()]), \
                    patch.object(b, 'source', side_effect=fake_source):
                with self.assertRaisesRegex(ValueError, 'missing deployment source'):
                    b.build('HEAD', True, output)
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
