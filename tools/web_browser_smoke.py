#!/usr/bin/env python3
"""Optional Chromium/Playwright smoke of native Web UI against synthetic API only.
Usage: python3 tools/web_browser_smoke.py /path/to/vatiolens-web
Requires Python playwright and Chromium (CHROMIUM env overrides path).
"""
import datetime as dt
import json
import os
import re
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

class Fixture(BaseHTTPRequestHandler):
    failed = False
    def log_message(self, *_):
        pass
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        now = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)
        meta = dict(observed_at=now.isoformat(), received_at=now.isoformat(), observed_ns='1760000000000000001', sign_convention='unverified')
        inv = dict(quality='experimental', correlation='candidate-only', acquisition_mode='cooperative-live')
        counters = dict(pv_daily_kwh=12.84, load_daily_kwh=9.62, grid_bought_daily_kwh=2.31, grid_sold_daily_kwh=3.15, battery_charge_daily_kwh=4.2, battery_discharge_daily_kwh=3.1)
        if u.path == '/grid_latest':
            if self.failed:
                self.send_error(503); return
            rows = [dict(meta, source_id='grid-test', quality='valid', power_mean_w=120, coverage_fraction=1, discontinuities=0)]
        elif u.path == '/inverter_latest':
            rows = [dict(meta, **inv, source_id='inv-test', grid_w=120, battery_w=-1070, pv1_w=1200, pv2_w=1250, load_w=1420, battery_soc_pct=78)]
        elif u.path == '/rpc/inverter_daily':
            rows = [dict(inv, **counters, sign_convention='unverified', local_day=now.astimezone(ZoneInfo('Europe/Madrid')).date().isoformat(), observed_at=now.isoformat())]
        elif u.path in ('/rpc/grid_buckets', '/rpc/inverter_buckets'):
            start = dt.datetime.fromisoformat(q['p_from'][0]); secs = int(q['p_bucket_seconds'][0]); rows = []
            for k in (0, 1, 3, 4):
                b = dict(bucket_start=(start + dt.timedelta(seconds=secs*k)).isoformat(), sign_conventions=['unverified'])
                if u.path == '/rpc/grid_buckets':
                    rows.append(dict(b, qualities=['valid'], coverage_s=secs, discontinuities=0, power_mean_weighted_w=120+k*20))
                else:
                    rows.append(dict(b, qualities=['experimental'], correlations=['candidate-only'], acquisition_modes=['cooperative-live'], pv1_mean_w=1200+k*100, pv2_mean_w=1250, load_mean_w=1420, battery_mean_w=-1070))
        else:
            self.send_error(404); return
        self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(json.dumps(rows).encode())

def main():
    binary = str(Path(sys.argv[1]).resolve())
    up = ThreadingHTTPServer(('127.0.0.1',0),Fixture); thread=threading.Thread(target=up.serve_forever,daemon=True);thread.start()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix='vatiolens-web-smoke-') as tmp:
        root=Path(tmp); jwt=root/'jwt'; pw=root/'password';jwt.write_text('mock-api-secret-not-production-012345');pw.write_text('mock-viewer-secret-not-production');jwt.chmod(0o600);pw.chmod(0o600)
        env=dict(os.environ,VATIOLENS_WEB_LISTEN=f'127.0.0.1:{port}',VATIOLENS_WEB_ALLOW_HTTP='true',VATIOLENS_WEB_API_URL=f'http://127.0.0.1:{up.server_port}',VATIOLENS_WEB_ALLOW_API_HTTP='true',VATIOLENS_WEB_JWT_FILE=str(jwt),VATIOLENS_WEB_PASSWORD_FILE=str(pw),VATIOLENS_WEB_GRID_SOURCE='grid-test',VATIOLENS_WEB_INVERTER_SOURCE='inv-test',VATIOLENS_WEB_CANDIDATE_DIRECTIONS='true',VATIOLENS_WEB_USER='viewer')
        proc=subprocess.Popen([binary],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=.1): break
                except OSError: time.sleep(.1)
            else: raise RuntimeError('fixture web startup failed')
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM','/usr/bin/chromium'),headless=True)
                context=browser.new_context(http_credentials={'username':'viewer','password':pw.read_text()},viewport={'width':1200,'height':900})
                page=context.new_page(); errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
                response = page.goto(f'http://127.0.0.1:{port}/')
                assert response is not None and response.ok
                csp = response.headers.get('content-security-policy', '')
                assert "script-src 'self'" in csp and "'unsafe-eval'" not in csp and "'unsafe-inline'" not in csp, csp
                print('BROWSER_CSP=PASS', flush=True)
                active = re.compile(r'(?:^|\s)active(?:\s|$)')
                expect(page.locator('#grid-line')).to_have_class(active, timeout=15000)
                expect(page.locator('#battery-dir')).to_have_text('Charge', timeout=15000)
                expect(page.locator('#daily-cards')).to_contain_text('12.84', timeout=15000)
                assert page.locator('#grid-line').get_attribute('marker-end')=='url(#arrow)'
                assert page.locator('#battery-line').get_attribute('marker-end')=='url(#arrow)'
                if os.getenv('WEB_SMOKE_SCREENSHOT'): page.screenshot(path=os.environ['WEB_SMOKE_SCREENSHOT'],full_page=True)
                print('BROWSER_OVERVIEW=PASS', flush=True)
                page.locator('[data-view=history]').click()
                for hours, seconds in (('24', 300), ('1', 60), ('168', 900)):
                    if page.locator('#range').input_value() != hours:
                        page.locator('#range').select_option(hours)
                    expect(page.locator('#history-state')).to_contain_text(f'· {seconds}s · W', timeout=20000)
                    expect(page.locator('#history-chart .series')).to_have_count(4)
                    for series in page.locator('#history-chart .series').all():
                        assert (series.get_attribute('d') or '').count('M') == 2, 'historical gap bridged or missing'
                    print(f'BROWSER_HISTORY_{hours}H=PASS', flush=True)
                page.locator('[data-view=diagnostics]').click()
                expect(page.locator('#provenance')).to_contain_text('1760000000000000001')
                print('BROWSER_DIAGNOSTICS=PASS', flush=True)
                page.locator('#lang').select_option('es')
                expect(page.locator('[data-view=overview]')).to_have_text('Resumen')
                page.locator('#theme').click()
                expect(page.locator('html')).to_have_attribute('data-theme', 'light')
                page.reload()
                expect(page.locator('[data-view=overview]')).to_have_text('Resumen')
                expect(page.locator('html')).to_have_attribute('data-theme', 'light')
                expect(page.locator('#grid-line')).to_have_class(active, timeout=15000)
                print('BROWSER_LANGUAGE_THEME_PERSISTENCE=PASS', flush=True)
                page.locator('[data-view=overview]').click()
                page.set_viewport_size({'width':390,'height':844})
                # Read layout through Chromium's protocol, without injecting eval into the page.
                cdp = context.new_cdp_session(page)
                try:
                    metrics = cdp.send('Page.getLayoutMetrics')
                    assert metrics['cssContentSize']['width'] <= metrics['cssLayoutViewport']['clientWidth'], metrics
                finally:
                    cdp.detach()
                print('BROWSER_NARROW_VIEWPORT=PASS', flush=True)
                Fixture.failed=True
                expect(page.locator('#grid-line')).not_to_have_class(active, timeout=25000)
                expect(page.locator('#grid-val')).to_have_text('—', timeout=5000)
                print('BROWSER_SOURCE_FAILURE=PASS', flush=True)
                assert not errors,errors
                browser.close()
            print('WEB_BROWSER_SMOKE=PASS (synthetic API; desktop/mobile, language/theme, gaps, source failure)')
        finally:
            proc.terminate();proc.wait(timeout=10);up.shutdown();up.server_close();thread.join(timeout=2)
if __name__=='__main__': main()
