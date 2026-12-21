#!/usr/bin/env python3
"""038E.6e.4b documentation capture, derived from tools/web_browser_smoke.py.
Synthetic API only; run through the isolated launcher.
Relative timestamps follow the local test clock, not a byte-reproducible image build.
"""
import datetime as dt
import json
import math
import hashlib
import struct
import importlib.metadata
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
            rows = []
            for days_ago in range(6, -1, -1):
                observed = now - dt.timedelta(days=days_ago)
                scaled = {k: round(v * (1 if days_ago == 0 else 0.8 + 0.04 * days_ago), 2) for k, v in counters.items()}
                rows.append(dict(inv, **scaled, sign_convention='unverified', local_day=observed.astimezone(ZoneInfo('Europe/Madrid')).date().isoformat(), observed_at=observed.isoformat()))
        elif u.path in ('/rpc/grid_buckets', '/rpc/inverter_buckets'):
            start = dt.datetime.fromisoformat(q['p_from'][0]); secs = int(q['p_bucket_seconds'][0]); rows = []
            count = int((dt.datetime.fromisoformat(q['p_to'][0]) - start).total_seconds() / secs)
            # The original smoke uses two segments. For the 24-hour illustration,
            # populate the whole window except a deliberate one-hour gap.
            indices = [k for k in range(count) if not 130 <= k < 142] if secs == 300 and count == 288 else (0, 1, 3, 4)
            for k in indices:
                b = dict(bucket_start=(start + dt.timedelta(seconds=secs*k)).isoformat(), sign_conventions=['unverified'])
                if secs == 300 and count == 288:
                    hour = (start + dt.timedelta(seconds=secs*k)).astimezone(ZoneInfo('Europe/Madrid')).hour + (start + dt.timedelta(seconds=secs*k)).astimezone(ZoneInfo('Europe/Madrid')).minute / 60
                    solar = max(0, math.sin(math.pi * (hour - 7) / 11)) * 3200 if 7 <= hour <= 18 else 0
                    load = 650 + 200 * (1 + math.sin(k / 8)) + (650 if 19 <= hour < 23 else 0)
                    battery = -min(1500, max(0, solar - load)) if solar > load else min(500, load - solar)
                    grid = load - solar - battery
                    pv1, pv2 = solar * .48, solar * .52
                else:
                    grid, pv1, pv2, load, battery = 120+k*20, 1200+k*100, 1250, 1420, -1070
                if u.path == '/rpc/grid_buckets':
                    rows.append(dict(b, qualities=['valid'], coverage_s=secs, discontinuities=0, power_mean_weighted_w=round(grid, 1)))
                else:
                    rows.append(dict(b, qualities=['experimental'], correlations=['candidate-only'], acquisition_modes=['cooperative-live'], pv1_mean_w=round(pv1, 1), pv2_mean_w=round(pv2, 1), load_mean_w=round(load, 1), battery_mean_w=round(battery, 1)))
        else:
            self.send_error(404); return
        self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(json.dumps(rows).encode())

def main():
    binary = str(Path(sys.argv[1]).resolve())
    output = Path(sys.argv[2]).resolve()
    output.mkdir(mode=0o700, exist_ok=False)
    # The launcher has already validated links, addresses and routes in this
    # namespace. Independently recheck namespace identity and interface flags.
    if os.readlink('/proc/self/ns/net') == os.environ['HOST_NETNS']:
        raise RuntimeError('host network namespace refused')
    interfaces = {name for _, name in socket.if_nameindex()}
    if interfaces not in ({'lo'}, {'lo', 'sit0'}):
        raise RuntimeError(f'unexpected network interfaces: {interfaces}')
    # SIOCGIFFLAGS reads administrative flags, not carrier/operstate.
    import fcntl
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        def flags(name):
            return struct.unpack_from('H', fcntl.ioctl(probe.fileno(), 0x8913, struct.pack('256s', name.encode())), 16)[0]
        if flags('lo') & 0x9 != 0x9:
            raise RuntimeError('loopback not UP/LOOPBACK')
        if 'sit0' in interfaces and flags('sit0') & 1:
            raise RuntimeError('sit0 unexpectedly UP')
    print('NETWORK_ISOLATION=PASS interfaces=' + ','.join(sorted(interfaces)), flush=True)
    captures = {}
    def capture(page, name, clip=None):
        path = output / (name + '.png')
        options = dict(path=str(path), animations='disabled', caret='hide')
        if clip is None:
            options['full_page'] = True
        else:
            options['clip'] = clip
        page.screenshot(**options)
        data = path.read_bytes()
        assert data[:8] == b'\x89PNG\r\n\x1a\n'
        width, height = struct.unpack('>II', data[16:24])
        assert width > 0 and height > 0 and len(data) > 5000
        captures[path.name] = {'sha256': hashlib.sha256(data).hexdigest(), 'width_px': width, 'height_px': height, 'bytes': len(data)}
        print(f'CAPTURE={path.name} width={width} height={height} sha256={captures[path.name]["sha256"]}', flush=True)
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
                browser=p.chromium.launch(headless=True)
                context=browser.new_context(http_credentials={'username':'viewer','password':pw.read_text()},viewport={'width':1440,'height':1440},device_scale_factor=2,reduced_motion='reduce',locale='en-GB',timezone_id='Europe/Madrid')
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
                expect(page.locator('html')).to_have_attribute('lang','en')
                expect(page.locator('html')).to_have_attribute('data-theme','dark')
                def check_brand(label):
                    logo = page.locator('.brand-logo img')
                    expect(logo).to_be_visible()
                    expect(logo).to_have_attribute('alt','VatioLens')
                    theme = page.locator('html').get_attribute('data-theme')
                    assert theme in ('light', 'dark') and label.endswith(theme), (label, theme)
                    expected = '/vatiolens-logo-light.png' if theme == 'light' else '/vatiolens-logo.png'
                    expect(logo).to_have_attribute('src', expected)
                    page.wait_for_function("expected => {const i=document.querySelector('.brand-logo img');return i.getAttribute('src')===expected && i.complete && i.naturalWidth>0 && i.naturalHeight>0;}", arg=expected)
                    print('BRAND_ASSET='+label+' '+expected, flush=True)
                    box = logo.bounding_box()
                    assert box and box['x'] >= 0 and box['x'] + box['width'] <= page.viewport_size['width'] + 1, 'logo clipped'
                    expect(page.locator('link[rel=icon]')).to_have_attribute('href','/favicon.png')
                    fav = page.evaluate("""async () => {const r=await fetch('/favicon.png'); const b=await r.blob(); const i=await createImageBitmap(b); return [r.status,b.type,i.width,i.height];}""")
                    assert fav[0]==200 and fav[1]=='image/png' and fav[2]==fav[3] and fav[2]>0, fav
                    if page.viewport_size['width']>=768:
                        controls=page.locator('header .controls').bounding_box()
                        assert controls and controls['x']>=box['x']+box['width'], 'header controls not alongside logo'
                    cdp = context.new_cdp_session(page)
                    try:
                        metrics = cdp.send('Page.getLayoutMetrics')
                        assert metrics['cssContentSize']['width'] <= metrics['cssLayoutViewport']['clientWidth'] + 1, metrics
                    finally:
                        cdp.detach()
                    print('BRAND_LAYOUT='+label+' PASS', flush=True)
                check_brand('desktop-dark')
                capture(page,'overview-dark')
                page.locator('#theme').click()
                expect(page.locator('html')).to_have_attribute('data-theme','light')
                check_brand('desktop-light')
                capture(page,'overview-light')
                # Preserve the heading and explanatory note, plus 24 CSS px of
                # background around the real daily counter section. No DOM/CSS edits.
                cards = page.locator('#daily-cards')
                heading = cards.locator('xpath=preceding-sibling::*[1]')
                note = cards.locator('xpath=following-sibling::*[1]')
                note.scroll_into_view_if_needed()
                boxes = [loc.bounding_box() for loc in (heading,cards,note)]
                assert all(boxes), 'counter section not visible'
                x = max(0,min(b['x'] for b in boxes)-24)
                y = min(b['y'] for b in boxes)-24
                right = min(1440,max(b['x']+b['width'] for b in boxes)+24)
                bottom = max(b['y']+b['height'] for b in boxes)+24
                assert y >= 0 and bottom <= 1440, 'counter crop would lose breathing room'
                capture(page,'daily-counters',dict(x=x,y=y,width=right-x,height=bottom-y))
                page.locator('#theme').click()
                expect(page.locator('html')).to_have_attribute('data-theme','dark')
                print('BROWSER_OVERVIEW=PASS', flush=True)
                page.locator('[data-view=history]').click()
                for hours, seconds in (('24', 300), ('1', 60), ('168', 900)):
                    if page.locator('#range').input_value() != hours:
                        page.locator('#range').select_option(hours)
                    expect(page.locator('#history-state')).to_contain_text(f'· {seconds}s · W', timeout=20000)
                    expect(page.locator('#history-chart .series')).to_have_count(4)
                    for series in page.locator('#history-chart .series').all():
                        assert (series.get_attribute('d') or '').count('M') == 2, 'historical gap bridged or missing'
                    if hours == '24':
                        expect(page.locator('#daily-table tr')).to_have_count(7, timeout=15000)
                        capture(page,'history-24h')
                    print(f'BROWSER_HISTORY_{hours}H=PASS', flush=True)
                page.locator('[data-view=diagnostics]').click()
                expect(page.locator('#provenance')).to_contain_text('1760000000000000001')
                capture(page,'diagnostics')
                print('BROWSER_DIAGNOSTICS=PASS', flush=True)
                page.locator('#lang').select_option('es')
                expect(page.locator('[data-view=overview]')).to_have_text('Resumen')
                page.locator('#theme').click()
                expect(page.locator('html')).to_have_attribute('data-theme', 'light')
                page.reload()
                expect(page.locator('[data-view=overview]')).to_have_text('Resumen')
                expect(page.locator('html')).to_have_attribute('data-theme', 'light')
                expect(page.locator('#grid-line')).to_have_class(active, timeout=15000)
                check_brand('reload-light')
                print('BROWSER_LANGUAGE_THEME_PERSISTENCE=PASS', flush=True)
                page.locator('[data-view=overview]').click()
                page.locator('#lang').select_option('en')
                expect(page.locator('html')).to_have_attribute('lang','en')
                page.set_viewport_size({'width':390,'height':844})
                # Read layout through Chromium's protocol, without injecting eval into the page.
                cdp = context.new_cdp_session(page)
                try:
                    metrics = cdp.send('Page.getLayoutMetrics')
                    assert metrics['cssContentSize']['width'] <= metrics['cssLayoutViewport']['clientWidth'], metrics
                finally:
                    cdp.detach()
                print('BROWSER_NARROW_VIEWPORT=PASS', flush=True)
                check_brand('mobile-light')
                capture(page,'overview-mobile')
                page.locator('#theme').click()
                expect(page.locator('html')).to_have_attribute('data-theme','dark')
                check_brand('mobile-dark')
                capture(page,'overview-mobile-dark')
                page.set_viewport_size({'width':768,'height':1024})
                check_brand('tablet-dark')
                capture(page,'overview-tablet-dark')
                page.locator('#theme').click()
                expect(page.locator('html')).to_have_attribute('data-theme','light')
                check_brand('tablet-light')
                capture(page,'overview-tablet-light')
                page.set_viewport_size({'width':1440,'height':1440})
                Fixture.failed=True
                expect(page.locator('#grid-line')).not_to_have_class(active, timeout=25000)
                expect(page.locator('#grid-val')).to_have_text('—', timeout=5000)
                expect(page.locator('#notice')).to_have_text('Missing or unavailable source.')
                capture(page,'degraded-grid')
                print('BROWSER_SOURCE_FAILURE=PASS', flush=True)
                assert not errors,errors
                assert set(captures) == {n+'.png' for n in ('overview-dark','overview-light','history-24h','daily-counters','diagnostics','overview-mobile','degraded-grid','overview-mobile-dark','overview-tablet-dark','overview-tablet-light')}
                manifest = {'revision':os.environ['CAPTURE_REVISION'],'tree':os.environ['CAPTURE_TREE'],'browser':browser.version,'playwright':importlib.metadata.version('playwright'),'captured_at_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'data':'synthetic only; relative timestamps follow capture clock','desktop_viewport_css_px':[1440,1440],'mobile_viewport_css_px':[390,844],'tablet_viewport_css_px':[768,1024],'device_scale_factor':2,'harness_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'screenshots':captures}
                (output/'manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
                browser.close()
            print('WEB_BROWSER_SMOKE=PASS (synthetic API; desktop/mobile, language/theme, gaps, source failure)')
        finally:
            try:
                proc.terminate()
                try: proc.wait(timeout=25)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=5)
            finally:
                up.shutdown();up.server_close();thread.join(timeout=2)
if __name__=='__main__': main()
