#!/usr/bin/env python3
"""Local MQTT 5 acceptance probes; no third-party dependency or secret logging."""
import json
import os
import socket
import struct
import sys
import uuid
from pathlib import Path


def varint(n):
    out = bytearray()
    while True:
        out.append(n % 128 | (128 if n >= 128 else 0))
        n //= 128
        if not n:
            return bytes(out)


def string(value):
    b = value.encode() if isinstance(value, str) else value
    return struct.pack('!H', len(b)) + b


class MQTT:
    def __init__(self, port):
        self.sock = socket.create_connection(('127.0.0.1', port), timeout=5)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.sock.close()

    def exact(self, n):
        buf = bytearray()
        while len(buf) < n:
            part = self.sock.recv(n-len(buf))
            if not part:
                raise EOFError('broker closed connection')
            buf.extend(part)
        return bytes(buf)

    def send(self, header, data):
        self.sock.sendall(bytes([header]) + varint(len(data)) + data)

    def recv(self):
        header = self.exact(1)[0]
        n = 0
        for i in range(4):
            b = self.exact(1)[0]
            n += (b & 127) * 128**i
            if b < 128:
                return header >> 4, self.exact(n)
        raise ValueError('invalid remaining length')

    def connect(self, user=None, password=None):
        flags = 2 if user is None else 0xc2
        payload = string('vat-probe-'+uuid.uuid4().hex)
        if user is not None:
            payload += string(user) + string(password)
        self.send(0x10, string('MQTT') + bytes([5, flags, 0, 30, 0]) + payload)
        kind, data = self.recv()
        assert kind == 2 and len(data) >= 3, 'invalid CONNACK'
        return data[1]

    def publish(self, topic, payload):
        self.send(0x32, string(topic) + b'\x00\x01\x00' + payload)
        kind, data = self.recv()
        assert kind == 4 and data[:2] == b'\x00\x01', 'invalid PUBACK'
        return data[2] if len(data) > 2 else 0

    def subscribe(self, topic):
        self.send(0x82, b'\x00\x01\x00' + string(topic) + b'\x00')
        kind, data = self.recv()
        assert kind == 9 and data[:2] == b'\x00\x01', 'invalid SUBACK'
        # Mosquitto may acknowledge a subscription but filter delivery via ACL.
        return data[-1]

    def receive(self):
        kind, data = self.recv()
        assert kind == 3, 'expected PUBLISH'
        size = int.from_bytes(data[:2], 'big')
        return data[2:2+size].decode()


def main():
    os.chdir(Path(__file__).resolve().parent)
    env = dict(x.split('=', 1) for x in Path('.env').read_text().splitlines() if '=' in x and not x.startswith('#'))
    port = int(os.environ.get('MQTT_PORT', env.get('MQTT_PORT', '11883')))
    grid = 'vatiolens/v1/grid-meter-01/grid/telemetry'
    inv = 'vatiolens/v1/inverter-01/inverter/telemetry'
    smoke = 'vatiolens/v1/standalone-probe/grid/telemetry'
    smokeinv = 'vatiolens/v1/standalone-probe/inverter/telemetry'

    def login(role):
        c = MQTT(port)
        try:
            assert c.connect('vatiolens-'+role, env['MQTT_'+role.upper()+'_PASSWORD']) == 0, 'authentication failed: '+role
        except BaseException:
            c.sock.close()
            raise
        return c

    if sys.argv[1:] == ['publish-smoke']:
        with login('smoke') as c:
            assert c.publish(smoke, sys.stdin.buffer.read()) in (0, 16), 'smoke publish denied'
        return
    if sys.argv[1:] == ['publish-inverter-smoke']:
        with login('smoke') as c:
            assert c.publish(smokeinv, sys.stdin.buffer.read()) in (0, 16), 'inverter smoke publish denied'
        return
    assert sys.argv[1:] == ['acl-test'], 'invalid mode'
    assert os.environ.get('VATIOLENS_DISPOSABLE') == '1', 'ACL test requires disposable instance'
    with MQTT(port) as c:
        assert c.connect() in (0x86, 0x87), 'anonymous connection not rejected'
    with MQTT(port) as c:
        assert c.connect('vatiolens-grid', 'incorrect') in (0x86, 0x87), 'incorrect password not rejected'
    print('AUTH_NEGATIVE=PASS')
    for role, allowed, denied in [('grid',grid,[inv,smoke]),('inverter',inv,[grid,smokeinv]),('smoke',smoke,[grid,inv]),('telegraf',None,[grid,inv,smoke,smokeinv])]:
        with login(role) as c:
            if allowed:
                assert c.publish(allowed,b'{}') in (0,16), 'allowed publish rejected: '+role
            for topic in denied:
                assert c.publish(topic,b'{}') == 0x87, 'forbidden publish not rejected: '+role
        print('WRITE_ACL='+role+' PASS')
    for topic in (smoke,smokeinv):
        with login('telegraf') as reader, login('grid') as denied, login('smoke') as publisher:
            assert reader.subscribe(topic) == 0, 'authorized subscribe failed'
            code = denied.subscribe(topic)
            assert code in (0,0x87), 'unexpected denied SUBACK'
            assert publisher.publish(topic,b'{}') in (0,16), 'smoke publish failed'
            assert reader.receive() == topic, 'authorized delivery missing'
            if code == 0:
                denied.sock.settimeout(1)
                try:
                    denied.receive()
                except socket.timeout:
                    pass
                else:
                    raise AssertionError('unauthorized delivery')
        print('READ_ACL='+topic+' PASS')
    print('MQTT_ACL_GATE=PASS')


if __name__ == '__main__':
    main()
