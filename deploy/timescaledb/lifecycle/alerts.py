"""Operational Kuma policy, separate from the diagnostic Health v1 contract."""
import concurrent.futures
import datetime as dt
import getpass
import json
import math
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import urllib.parse as url
import warnings

SCOPES = ('core', 'grid', 'inverter', 'recoverability')
# Trip at strictly greater than the alert age; clear on diagnostic freshness.
LIMITS = {'grid': (120, 30), 'inverter': (600, 120)}
PERSISTENCE = 900
MAX_OBSERVATION_GAP = 180


def need(ok, message):
    if not ok:
        raise RuntimeError(message)


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def epoch(value):
    stamp = dt.datetime.fromisoformat(value)
    need(stamp.tzinfo is not None, 'timestamp must include timezone')
    return stamp.timestamp()


def initial_state():
    return {'version': 1, 'source_down': {s: False for s in LIMITS},
            'recovery': {'since': None, 'last': None, 'latched': False}}


def validate_state(state):
    need(isinstance(state, dict) and state.get('version') == 1, 'invalid alert state')
    sources, r = state.get('source_down'), state.get('recovery')
    need(isinstance(sources, dict) and set(sources) == set(LIMITS)
         and all(type(v) is bool for v in sources.values()), 'invalid source state')
    need(isinstance(r, dict) and set(r) == {'since', 'last', 'latched'}
         and type(r['latched']) is bool, 'invalid recovery state')
    need((r['since'] is None and r['last'] is None) or
         (number(r['since']) and number(r['last']) and r['since'] <= r['last']),
         'invalid recovery interval')
    return state


def decide(report, previous, services=()):
    """Return UP=True, DOWN=False, unobservable=None, and new persistent state.

    UNKNOWN never becomes an UP heartbeat. A known degraded recoverability
    check is within the operational grace period until 900 observed seconds.
    No extrapolation across missing reports; an already latched alert clears
    only on a confirmed healthy observation.
    """
    validate_state(previous)
    now = epoch(report['at'])
    h = report.get('health', {})
    if not isinstance(h, dict) or h.get('version') != 1:
        h = {}
    checks = h.get('checks', {})
    if not isinstance(checks, dict):
        checks = {}
    expected_services = {f'service_{i}': name for i, name in enumerate(services, 1)}
    # The diagnostic aggregate also treats two stale sources as core unhealthy.
    # Operational Core is intentionally the infrastructure checks themselves;
    # source loss is reported by the respective source alert(s).
    core = (h.get('services') == expected_services and
            all(checks.get(k) == 'HEALTHY' for k in ('database', 'disk', *expected_services)) and
            report.get('checks', {}).get('monitor') != 'FAIL' and
            'monitor_error' not in report.get('metrics', {}))
    state = initial_state()
    state['source_down'] = previous['source_down'].copy()
    state['recovery'] = previous['recovery'].copy()
    result = {'core': bool(core)}
    for name, (trip, clear) in LIMITS.items():
        key = name + '_telemetry'
        source = h.get('sources', {}).get(name, {})
        metric = report.get('metrics', {}).get(key)
        if (source.get('freshness') not in ('HEALTHY', 'UNHEALTHY') or
                not isinstance(metric, dict) or 'age_s' not in metric or
                key + '_error' in report.get('metrics', {})):
            result[name] = None
            continue
        age = metric['age_s']
        if age is None and source['freshness'] == 'UNHEALTHY':
            down = True  # successful query found no sample at all
        elif not number(age) or age < -5:
            result[name] = None
            continue
        elif age > trip:
            down = True
        elif age <= clear and source['freshness'] == 'HEALTHY':
            down = False
        elif age > clear and source['freshness'] == 'UNHEALTHY':
            down = state['source_down'][name]
        else:
            result[name] = None  # inconsistent diagnostic observation
            continue
        state['source_down'][name] = down
        result[name] = not down
    recovery = h.get('recoverability')
    r = state['recovery']
    if recovery == 'HEALTHY':
        r.update(since=None, last=None, latched=False)
        result['recoverability'] = True
    elif recovery in ('DEGRADED', 'UNHEALTHY'):
        if r['since'] is None or not 0 <= now - r['last'] <= MAX_OBSERVATION_GAP:
            r.update(since=now, last=now)
        r['last'] = now
        r['latched'] = r['latched'] or now - r['since'] >= PERSISTENCE
        result['recoverability'] = not r['latched']
    else:
        r.update(since=None, last=None)
        result['recoverability'] = None
    return result, state


def secure_dir(path):
    s = path.lstat()
    need(stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and
         stat.S_IMODE(s.st_mode) == 0o700 and path.resolve() == path,
         'unsafe scoped configuration')


def present(path):
    return path.exists() or path.is_symlink()


def syncdir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def normalize(value, validate, allow_http):
    u = url.urlsplit(value.strip())
    # Accept the default query copied from the Kuma UI, never preserve it.
    if u.query:
        pairs = url.parse_qsl(u.query, keep_blank_values=True, strict_parsing=True)
        need(len(pairs) == 3 and dict(pairs) == {'status': 'up', 'msg': 'OK', 'ping': ''},
             'unsupported push URL query')
        u = u._replace(query='')
    return validate(url.urlunsplit(u), allow_http)


def configure(root, validate, private_text, write_atomic, json_write, allow_http=False):
    """Interactive only. Existing legacy push remains in parallel until cutover."""
    path = root / 'kuma-scoped'
    need(not present(path), 'scoped configuration already exists')
    need(sys.stdin.isatty() and sys.stderr.isatty(), 'interactive terminal required')
    legacy = root / 'kuma.url'
    used = set()
    if present(legacy):
        used.add(url.urlsplit(private_text(legacy)).path)
    values = {}
    for name in SCOPES:
        for _ in range(3):
            with warnings.catch_warnings():
                warnings.simplefilter('error', getpass.GetPassWarning)
                value = getpass.getpass(f'VatioLens - {name.title()} URL Push (oculta): ')
            try:
                value = normalize(value, validate, allow_http)
                token_path = url.urlsplit(value).path
                need(token_path not in used, 'duplicate push token')
            except (ValueError, RuntimeError):
                print('URL no válida, repetida o HTTP no autorizado; reintenta.', file=sys.stderr, flush=True)
                continue
            used.add(token_path)
            values[name] = value
            break
        else:
            raise RuntimeError('invalid scoped URL')
    stage = Path(tempfile.mkdtemp(prefix='.kuma-scoped-', dir=root))
    try:
        secure_dir(stage)
        for name, value in values.items():
            write_atomic(stage / (name + '.url'), (value + '\n').encode())
        if allow_http:
            write_atomic(stage / 'allow-http', b'explicit operator opt-in\n')
        if present(legacy):
            write_atomic(stage / 'legacy-active', b'parallel transition\n')
        json_write(stage / 'state.json', initial_state())
        syncdir(stage)
        os.rename(stage, path)
        syncdir(root)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    print('KUMA_SCOPED_CONFIGURED=PASS (tokens not logged)', flush=True)


def deliver(root, report, services, push, private_text, json_write):
    path = root / 'kuma-scoped'
    secure_dir(path)
    try:
        previous = json.loads(private_text(path / 'state.json'))
        states, state = decide(report, previous, services)
        json_write(path / 'state.json', state)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        # Do not silently reset alert hysteresis or emit artificial UP on bad state.
        states = {name: None for name in SCOPES}
        states['core'] = False
        print('KUMA_SCOPED_STATE=FAIL', flush=True)
    deliveries = {name: {'alert': ('UNKNOWN' if value is None else 'UP' if value else 'DOWN'),
                         'delivery': 'SKIPPED' if value is None else 'FAILED'}
                  for name, value in states.items()}
    tasks = {name: (path / (name + '.url'), value, present(path / 'allow-http'))
             for name, value in states.items() if value is not None}
    legacy = present(path / 'legacy-active')
    if legacy:
        tasks['legacy'] = (root / 'kuma.url', report['healthy'], present(root / 'kuma.allow-http'))
    result = {'at': report['at'], 'scopes': deliveries, 'legacy': 'DISABLED' if not legacy else 'FAILED'}
    # Four independent bounded HTTP requests must not multiply the existing
    # systemd check timeout. Reuse monitor.push (TLS policy, no redirects).
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        jobs = {pool.submit(push, p, status, allow_http=allow): name
                for name, (p, status, allow) in tasks.items()}
        for future in concurrent.futures.as_completed(jobs):
            name = jobs[future]
            try:
                future.result()
                outcome = 'ACK'
            except Exception:
                outcome = 'FAILED'  # exception text may contain the secret URL
            if name == 'legacy':
                result['legacy'] = outcome
            else:
                deliveries[name]['delivery'] = outcome
    json_write(path / 'status.json', result)
    print('KUMA_SCOPED ' + json.dumps(result, sort_keys=True), flush=True)
    need(all(x['delivery'] != 'FAILED' for x in deliveries.values()) and result['legacy'] != 'FAILED',
         'scoped push failed')


def recent_ack(root, private_text, now=None):
    path = root / 'kuma-scoped'
    secure_dir(path)
    status = json.loads(private_text(path / 'status.json'))
    age = (dt.datetime.now(dt.timezone.utc).timestamp() if now is None else now) - epoch(status['at'])
    need(0 <= age < 150 and set(status['scopes']) == set(SCOPES), 'scoped delivery not recent')
    need(all(v['delivery'] == 'ACK' and v['alert'] in ('UP', 'DOWN') for v in status['scopes'].values()),
         'scoped delivery incomplete')
    return status


def cutover(root, private_text):
    recent_ack(root, private_text)
    path = root / 'kuma-scoped'
    marker = path / 'legacy-active'
    if present(marker):
        private_text(marker)
        marker.unlink()
        syncdir(path)
    print('KUMA_SCOPED_CUTOVER=PASS (legacy URL preserved, delivery disabled)', flush=True)
