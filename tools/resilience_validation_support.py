"""Disposable-stack resilience scenario functions.
Extracted from the historical reference implementation; no implicit site discovery.
"""
import copy
import hashlib
import re
import time
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "deploy/standalone-sql"))
from bootstrap import need
from smoke import SOURCES, fixture, publish, check_rows, fingerprint, security, wait, MQTT

SUBSCRIBED = b'MQTT_SUBSCRIBED qos=1'

def count_events(stack, marker):
    return stack.compose('logs', '--no-color', 'ingestor').count(marker)

def new_subscription(stack, previous):
    wait('INGESTOR_RESUBSCRIBED', lambda: count_events(stack, SUBSCRIBED) > previous, 180)

def send_batch(stack, n):
    ns = time.time_ns()
    rows = []
    for kind in SOURCES:
        for i in range(n):
            p = fixture(kind, ns + i)
            rows.append((kind, p, publish(stack, kind, p)))
    return rows

def verify(stack, rows, label):
    wait(label, lambda: check_rows(stack, rows), 180)
    for kind in SOURCES:
        expected = sum(k == kind for k, _, _ in rows)
        need(stack.sql(f'SELECT count(*) FROM telemetry.{kind}_telemetry;') == str(expected), 'unexpected row count')
    print(f'EXACT_ROWS=PASS grid={sum(k == "grid" for k, _, _ in rows)} inverter={sum(k == "inverter" for k, _, _ in rows)}', flush=True)

def check_replays(stack, rows):
    before = fingerprint(stack)
    # Wait for explicit duplicate processing rather than sleeping and guessing.
    old = count_events(stack, b'INGEST outcome=duplicate')
    for kind, p, raw in rows:
        need(publish(stack, kind, p) == raw, 'replay bytes changed')
    wait('DUPLICATE_REPLAY_PROCESSED', lambda: count_events(stack, b'INGEST outcome=duplicate') >= old + len(rows), 120)
    need(fingerprint(stack) == before, 'duplicate changed stored records')
    kind, p, _ = rows[0]
    altered = copy.deepcopy(p)
    altered['power_mean_w'] += 1
    conflict = publish(stack, kind, altered)
    topic = f'vatiolens/v1/{SOURCES[kind]}/{kind}/telemetry'
    invalid = b'{invalid-json'
    with MQTT(stack.port('mosquitto', 1883)) as c:
        need(c.connect('vatiolens-grid', stack.values['MQTT_GRID_PASSWORD']) == 0, 'publisher auth')
        need(c.publish(topic, invalid) in (0, 16), 'invalid fixture publish failed')
    for raw, reason in ((conflict, 'identity_conflict'), (invalid, 'invalid_json')):
        h = hashlib.sha256(raw).hexdigest()
        th = hashlib.sha256(topic.encode()).hexdigest()
        wait('QUARANTINE_' + reason.upper(), lambda: stack.sql(f"SELECT count(*) FROM telemetry.rejected_messages WHERE payload_sha256='{h}' AND topic_sha256='{th}' AND reason='{reason}';") == '1', 120)
    need(fingerprint(stack) == before, 'conflict or invalid payload changed records')
    print('REPLAY_AND_QUARANTINE=PASS', flush=True)

def run(stack):
    # The historical CLI's production exclusion is now enforced at the
    # reusable entry point, before touching the supplied container stack.
    need(isinstance(stack.project, str) and re.fullmatch(r'vatiolens-test-(?:038d2b|resilience)-[a-z0-9][a-z0-9-]{0,20}', stack.project), 'dedicated resilience test project required')
    stack.own()
    need(not stack.ids(), 'fresh disposable project required')
    need(not stack.run(stack.d+['volume','ls','-q','--filter','label=com.docker.compose.project='+stack.project]).strip(), 'fresh disposable volumes required')
    stack.bootstrap('minimal')
    security(stack, False)
    new_subscription(stack, 0)
    all_rows = send_batch(stack, 2)
    verify(stack, all_rows, 'BASELINE')
    # Stop SQL only. The real ingestor must fail without ACK and restart
    # automatically. Do not explicitly restart it when bringing SQL back.
    stack.own()
    previous = count_events(stack, SUBSCRIBED)
    errors = count_events(stack, b'INGESTOR_STOP SQL write failed; message not acknowledged')
    stack.compose('stop', '--timeout', '15', 'timescaledb')
    pending = send_batch(stack, 12)
    wait('SQL_FAILURE_UNACKNOWLEDGED', lambda: count_events(stack, b'INGESTOR_STOP SQL write failed; message not acknowledged') > errors, 120)
    stack.own()
    stack.compose('start', 'timescaledb')
    wait('SQL_READY_AFTER_OUTAGE', lambda: stack.sql('SELECT 1;') == '1', 180)
    new_subscription(stack, previous)
    all_rows += pending
    verify(stack, all_rows, 'SQL_OUTAGE_REPLAY')
    # Lose the broker while the ingestor is connected; restart only the broker.
    previous = count_events(stack, SUBSCRIBED)
    errors = count_events(stack, b'INGESTOR_STOP MQTT connection lost')
    stack.own()
    stack.compose('stop', '--timeout', '15', 'mosquitto')
    wait('MQTT_CONNECTION_LOST', lambda: count_events(stack, b'INGESTOR_STOP MQTT connection lost') > errors, 120)
    stack.compose('start', 'mosquitto')
    stack.wait_broker()
    new_subscription(stack, previous)
    all_rows += send_batch(stack, 2)
    verify(stack, all_rows, 'BROKER_AUTOMATIC_RECONNECT')
    # Queue messages for an offline persistent subscriber, then cleanly restart
    # the broker to verify that its on-disk session survives the restart.
    previous = count_events(stack, SUBSCRIBED)
    before = fingerprint(stack)
    stack.own()
    stack.compose('stop', '--timeout', '15', 'ingestor')
    pending = send_batch(stack, 12)
    need(fingerprint(stack) == before, 'offline subscriber unexpectedly wrote SQL')
    stack.compose('stop', '--timeout', '15', 'mosquitto')
    stack.compose('start', 'mosquitto')
    stack.wait_broker()
    need(fingerprint(stack) == before, 'SQL changed while ingestor stopped')
    stack.compose('start', 'ingestor')
    new_subscription(stack, previous)
    all_rows += pending
    verify(stack, all_rows, 'PERSISTENT_SESSION_BROKER_RESTART')
    check_replays(stack, all_rows[:4])
    verify(stack, all_rows, 'FINAL_EXACT_DATA')
    print('MQTT_SQL_RESILIENCE_BASELINE=PASS', flush=True)
