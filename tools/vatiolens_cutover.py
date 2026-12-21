"""Reference cutover validation functions (no automatic deployment).
Extracted from the historical reference implementation; no implicit site discovery.
"""
import copy
import re
import tomllib
from pathlib import Path
import grafana_sql_runtime as r
import influx_history as h

ROOT = Path(__file__).resolve().parents[1]

CONF_IN = '/etc/telegraf/telegraf.conf'

PROFILE = 'vatiolens-legacy'

SOURCE_RE = re.compile(r'vatiolens/v1/(?:\+|[A-Za-z0-9_-]+)/(?P<family>grid|inverter)/telemetry')

def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def exclusive_config(raw):
    """Strict allowlist, not a heuristic based on the filename."""
    doc = tomllib.loads(raw.decode())
    need(set(doc) <= {'agent', 'global_tags', 'inputs', 'outputs'}, 'non-VatioLens plugin sections; refusing to stop Telegraf')
    need(set(doc.get('inputs', {})) == {'mqtt_consumer'}, 'other input types present')
    need(set(doc.get('outputs', {})) == {'influxdb_v2'}, 'other output types present')
    inputs = doc['inputs']['mqtt_consumer']
    outputs = doc['outputs']['influxdb_v2']
    need(len(inputs) == 2 and len(outputs) == 1, 'unexpected plugin count')
    families = []
    for plugin in inputs:
        topics = plugin.get('topics', [])
        need(len(topics) == 1 and isinstance(topics[0], str), 'unexpected MQTT subscription count')
        m = SOURCE_RE.fullmatch(topics[0])
        need(m is not None, 'MQTT subscription outside VatioLens telemetry')
        family = m['family']
        need(topics[0].split('/')[2] in ('+', {'grid':'grid-meter-01','inverter':'inverter-01'}[family]), 'unexpected fixed source')
        parsers = plugin.get('json_v2', [])
        need(plugin.get('data_format') == 'json_v2' and len(parsers) == 1 and parsers[0].get('measurement_name') == family+'_telemetry', 'unexpected MQTT parser')
        families.append(family)
    need(sorted(families) == ['grid','inverter'], 'unexpected MQTT families')
    need(outputs[0].get('bucket') == 'vatiolens' and not outputs[0].get('bucket_tag'), 'output is not restricted to VatioLens bucket')
    need(not doc.get('agent', {}).get('config_url'), 'remote configuration not supported')
    return True

def allowed_argv(argv):
    if not argv or Path(argv[0]).name != 'telegraf':
        return False
    args = argv[1:]
    seen = set()
    while args:
        arg = args.pop(0)
        key, sep, value = arg.partition('=')
        if key not in ('--config','-config','--config-directory','-config-directory'):
            return False
        key = key.lstrip('-')
        if key in seen:
            return False
        seen.add(key)
        if not sep:
            if not args:
                return False
            value = args.pop(0)
        if value != (CONF_IN if key == 'config' else '/etc/telegraf/telegraf.d'):
            return False
    return True

def profile_override(old, service):
    candidate = copy.deepcopy(old)
    need(set(candidate) == {'services','networks'} and service not in candidate['services'], 'existing override is not the expected SQL-only override')
    need(len(candidate['services']) == 1 and len(candidate['networks']) == 1, 'unexpected existing override contents')
    candidate['services'][service] = {'profiles':[PROFILE], 'restart':'no'}
    return candidate

def profile_only(before, after, service):
    expected = copy.deepcopy(before)
    if service not in expected.get('services', {}) or expected['services'][service].get('profiles'):
        return False
    expected['services'][service].update(profiles=[PROFILE], restart='no')
    return expected == after

def prefix_matches(previous, actual):
    return all({k:previous['sources'][t][k] for k in ('first_ns','last_ns','points')} == actual[t] for t in h.TABLES)

if __name__ == "__main__":
    raise SystemExit("Historical site cutover launcher is not distributed. See deploy/grafana-sql/cutover.md.")
