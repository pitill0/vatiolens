"""Pure, additive health policy; legacy delivery is deliberately unchanged."""


def evaluate(checks, *, unknown=(), services=(), require_oss=False,
             require_jobs=False, archive_configured=False, supervised=False):
    """Classify explicit observations, never infer success from absent checks."""
    unknown = set(unknown)
    expected = {'database': 'core', 'disk': 'core', 'backup': 'recoverability',
                'oss': 'recoverability', 'jobs': 'recoverability',
                'archives': 'recoverability'}
    for source in ('grid', 'inverter'):
        expected[source+'_telemetry'] = source
        expected[source+'_telemetry_continuity'] = source
    for index, _ in enumerate(services, 1):
        expected[f'service_{index}'] = 'core'
    if supervised:
        expected['backup_scheduler'] = 'recoverability'
    optional = set()
    if not require_oss: optional.add('oss')
    if not require_jobs: optional.add('jobs')
    if not archive_configured: optional.add('archives')
    reasons = []
    outcomes = {}
    def reason(key, status, code):
        reasons.append({'check': key, 'status': status, 'code': code})
    for key, scope in expected.items():
        value = checks.get(key)
        if key in unknown or value not in ('PASS', 'WARN', 'FAIL', 'NOT_CONFIGURED'):
            status = 'UNKNOWN'
            reason(key, status, 'EVALUATION_UNAVAILABLE')
        elif value == 'NOT_CONFIGURED' and key in optional:
            status = 'NOT_CONFIGURED'
        elif value == 'PASS':
            status = 'HEALTHY'
        else:
            status = 'UNHEALTHY' if value != 'WARN' and scope == 'core' else 'DEGRADED'
            reason(key, status, 'CHECK_'+value)
        outcomes[key] = status
    # Unclassified or wrapper failures cannot be silently ignored.
    for key in sorted(set(checks)-set(expected)):
        if checks[key] != 'PASS' or key in unknown:
            reason(key, 'UNKNOWN', 'UNCLASSIFIED_CHECK')
    both_stale = all(checks.get(s+'_telemetry') == 'FAIL' and s+'_telemetry' not in unknown
                     for s in ('grid', 'inverter'))
    if both_stale:
        reason('sources', 'UNHEALTHY', 'BOTH_SOURCES_FRESHNESS_FAILED')
    def aggregate(states):
        for status in ('UNHEALTHY', 'UNKNOWN', 'DEGRADED'):
            if status in states: return status
        return 'HEALTHY'
    sources = {}
    for source in ('grid', 'inverter'):
        key = source+'_telemetry'
        freshness = outcomes[key]
        if freshness == 'DEGRADED' and checks.get(key) == 'FAIL': freshness = 'UNHEALTHY'
        sources[source] = {'availability': 'UNKNOWN', 'freshness': freshness,
                           'continuity': outcomes[key+'_continuity'], 'recovery': 'UNKNOWN'}
    return {'version': 1, 'status': aggregate([r['status'] for r in reasons]),
            'core': aggregate([outcomes[k] for k,v in expected.items() if v == 'core'] +
                              (['UNHEALTHY'] if both_stale else [])),
            'sources': sources, 'recoverability': aggregate([outcomes[k] for k,v in expected.items() if v == 'recoverability']),
            'checks': outcomes, 'services': {f'service_{i}': name for i,name in enumerate(services,1)},
            'reasons': reasons}
