"""Synthetic benchmark and database edition validation helpers.
Extracted from the historical reference implementation; no implicit site discovery.
"""
import datetime as dt
import re
import time
from grafana_query_support import need

BENCHMARK_BATCH_SECONDS = 3600

BENCHMARK_BATCHES = 24

BENCHMARK_START = dt.datetime(2026, 10, 25, tzinfo=dt.timezone.utc)

def sql_failure(raw):
    states = re.findall(rb'(?:ERROR|FATAL):\s+([0-9A-Z]{5}):', raw)
    state = states[-1].decode() if states else 'unknown'
    # Only emit fixed classifications, not error detail, SQL or values.
    if state == '57014':
        category = ('statement-timeout' if b'canceling statement due to statement timeout' in raw
                    else 'query-canceled')
    elif state == '0A000':
        lower=raw.lower()
        if b'license' in lower and (b'apache' in lower or b'not supported' in lower):
            category='edition-license'
        else:
            category='unsupported-feature'
    elif state == '55P03':
        category = 'lock-unavailable'
    else:
        category = 'sql-error' if states else 'client-or-sql-error'
    return state, category

def checked_sql(stack, label, query):
    start = time.monotonic()
    offset = stack.log.stat().st_size if stack.log.exists() else 0
    try:
        result = stack.sql('\\set VERBOSITY verbose\n'+query)
    except RuntimeError:
        # Read only this failed operation's log tail, not prior SQLSTATEs.
        raw = b''
        if stack.log.exists():
            with stack.log.open('rb') as log:
                log.seek(max(offset, stack.log.stat().st_size-65536))
                raw = log.read(65536)
        state, category = sql_failure(raw)
        markers = re.findall(rb'LIFECYCLE_DDL view=(grid_1m|grid_15m|grid_daily|inverter_1m|inverter_15m)(?:\s|$)', raw)
        location = (' view='+markers[-1].decode()) if markers else ''
        print(f'SQL_FAILURE step={label} state={state} category={category}{location} elapsed_s={time.monotonic()-start:.2f}',flush=True)
        raise
    print(f'SQL_STEP step={label} elapsed_s={time.monotonic()-start:.2f} PASS',flush=True)
    return result

def benchmark_sql(kind, message_id, batch):
    need(kind in ('grid','inverter') and re.fullmatch('[0-9a-f]{64}',message_id),'invalid benchmark seed')
    need(type(batch) is int and 0 <= batch < BENCHMARK_BATCHES,'invalid benchmark batch')
    step=1 if kind=='grid' else 30
    start=BENCHMARK_START+dt.timedelta(seconds=batch*BENCHMARK_BATCH_SECONDS)
    end=start+dt.timedelta(seconds=BENCHMARK_BATCH_SECONDS)
    # Materialize the seed and prepared composite. Expanding a non-materialized
    # composite with .* can evaluate jsonb_populate_record once per column.
    # Each batch is atomic, bounded, and has an exact RETURNING row count.
    return f"""SET statement_timeout='60s'; SET lock_timeout='3s'; SET timezone='UTC';
WITH seed AS MATERIALIZED (SELECT to_jsonb(s) AS original, s.payload FROM telemetry.{kind}_telemetry s WHERE message_id='{message_id}'),
 stamps AS (SELECT t, to_char(t AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS')||'.000000000Z' AS stamp,
 encode(sha256(convert_to('{kind}-benchmark-'||t::text,'UTF8')),'hex') AS mid
 FROM generate_series('{start.isoformat()}'::timestamptz,'{end.isoformat()}'::timestamptz-INTERVAL '{step} seconds',INTERVAL '{step} seconds') t),
 payloads AS MATERIALIZED (SELECT original,t,stamp,mid,seed.payload||jsonb_build_object('timestamp_utc',stamp,'message_id',mid) AS p FROM seed CROSS JOIN stamps),
 prepared AS MATERIALIZED (SELECT jsonb_populate_record(NULL::telemetry.{kind}_telemetry,
 original||jsonb_build_object('observed_at',t,'observed_ns',(extract(epoch FROM t)*1000000000)::bigint,'timestamp_utc',stamp,'message_id',mid,'payload',p,'payload_sha256',encode(sha256(convert_to(p::text,'UTF8')),'hex'))) AS row_data FROM payloads),
 inserted AS (INSERT INTO telemetry.{kind}_telemetry SELECT (row_data).* FROM prepared RETURNING 1)
SELECT count(*) FROM inserted;"""

def load_benchmark(stack, kind, message_id):
    step=1 if kind=='grid' else 30
    expected=BENCHMARK_BATCH_SECONDS//step
    total=0
    for batch in range(BENCHMARK_BATCHES):
        result=checked_sql(stack,f'bulk-{kind}-{batch+1:02d}',benchmark_sql(kind,message_id,batch))
        need(result==str(expected),f'benchmark {kind} batch {batch+1} inserted count mismatch')
        total+=int(result)
    need(total==86400//step,'benchmark day count mismatch')
    print(f'BENCHMARK_BATCHES kind={kind} batches={BENCHMARK_BATCHES} rows={total} PASS',flush=True)
    return total

OSS_DIGEST = 'sha256:c5e08f5c8adfd90b330c5812f7dd8fdf939e2169a182faa18e42895e9c041815'

def community_digest(output):
    matches = re.findall(rb'^Digest: (sha256:[0-9a-f]{64})\s*$', output, re.M)
    need(len(matches)==1, 'community pull did not report a unique digest')
    digest = matches[0].decode()
    need(digest != OSS_DIGEST, 'community pull resolved to known Apache-only digest')
    return 'timescale/timescaledb@'+digest

def check_edition(sql, expected):
    edition=sql('SHOW timescaledb.license;')
    need(edition in ('apache','timescale'), 'unknown TimescaleDB edition')
    print('TIMESCALE_EDITION expected='+expected+' actual='+edition,flush=True)
    need(edition==expected, 'unexpected TimescaleDB edition; no lifecycle DDL executed')
