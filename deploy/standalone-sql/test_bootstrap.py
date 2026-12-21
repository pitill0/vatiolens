import base64
import hashlib
import hmac
import json
import os
import tempfile
import unittest
from unittest.mock import patch
import subprocess as sp
from pathlib import Path
from bootstrap import PORTS, SECRET_KEYS, Stack, read_env, token, published_port, failure_kind, normalize_bind_assets, PUBLIC_BINDS
from smoke import fixture, SOURCES, INV


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'.env'
        self.values={k:'a'*64 for k in SECRET_KEYS};self.values.update(PORTS)
    def tearDown(self):self.tmp.cleanup()
    def write(self,extra=''):
        self.path.write_text(''.join(f'{k}={v}\n' for k,v in self.values.items())+extra);self.path.chmod(0o600)
    def test_roundtrip(self):
        self.write();self.assertEqual(read_env(self.path),self.values)
    def test_permissions(self):
        self.write();self.path.chmod(0o644)
        with self.assertRaises(RuntimeError):read_env(self.path)
    def test_symlink(self):
        self.write();other=self.path.with_name('other');other.symlink_to(self.path)
        with self.assertRaises(RuntimeError):read_env(other)
    def test_duplicate(self):
        self.write('API_PORT=0\n')
        with self.assertRaises(RuntimeError):read_env(self.path)
    def test_secret(self):
        self.values['API_DB_PASSWORD']='not-hex';self.write()
        with self.assertRaises(RuntimeError):read_env(self.path)
    def test_ports(self):
        self.values['API_PORT']=self.values['MQTT_PORT'];self.write()
        with self.assertRaises(RuntimeError):read_env(self.path)
        self.values.update({k:'0' for k in PORTS});self.write();self.assertEqual(read_env(self.path),self.values)
    def test_project(self):
        with self.assertRaises(RuntimeError):Stack('production')
        self.assertEqual(Stack('vatiolens-test-abc').project,'vatiolens-test-abc')
    def test_token(self):
        a,b,c=token(self.values,exp=123).split('.')
        p=json.loads(base64.urlsafe_b64decode(b+'='*(-len(b)%4)))
        self.assertEqual(p,dict(role='vatiolens_api_reader',aud='vatiolens-api',exp=123))
        self.assertEqual(base64.urlsafe_b64decode(c+'='*(-len(c)%4)),hmac.new(self.values['API_JWT_SECRET'].encode(),(a+'.'+b).encode(),hashlib.sha256).digest())
    def test_fixture(self):
        ns=1760000000123456789
        for k in SOURCES:
            p=fixture(k,ns);self.assertEqual(p['source_id'],SOURCES[k]);self.assertTrue(p['timestamp_utc'].endswith('.123456789Z'))
            self.assertEqual(len(p['message_id']),64)
            if k=='inverter':self.assertEqual(set(p['values']),set(INV))
        self.assertNotEqual(fixture('grid',ns)['message_id'],fixture('inverter',ns)['message_id'])
    def port_info(self, stack, service='mosquitto', host='127.0.0.1', port='49152'):
        return {'Config':{'Labels':{'com.docker.compose.project':stack.project,
                'com.docker.compose.project.working_dir':str(stack.here),
                'com.docker.compose.service':service}}, 'State':{'Running':True},
                'NetworkSettings':{'Ports':{'1883/tcp':[{'HostIp':host,'HostPort':port}]}}}
    def test_dynamic_port_uses_runtime_inspect(self):
        stack=Stack('vatiolens-test-abc',self.path.parent)
        info=self.port_info(stack)
        with patch.object(stack,'ids',return_value=['a']), patch.object(stack,'run',return_value=json.dumps([info]).encode()) as run:
            self.assertEqual(stack.port('mosquitto',1883),49152)
            run.assert_called_once_with(stack.d+['inspect','a'])
    def test_port_rejects_nonloopback(self):
        stack=Stack('vatiolens-test-abc',self.path.parent)
        for host in ('0.0.0.0','::','::1'):
            with self.assertRaises(RuntimeError):published_port(self.port_info(stack,host=host),1883)
    def test_port_rejects_missing_multiple_and_zero(self):
        stack=Stack('vatiolens-test-abc',self.path.parent)
        for bindings in (None,[],[{'HostIp':'127.0.0.1','HostPort':'0'}],[{'HostIp':'127.0.0.1','HostPort':'12'}]*2):
            info=self.port_info(stack);info['NetworkSettings']['Ports']['1883/tcp']=bindings
            with self.assertRaises(RuntimeError):published_port(info,1883)
        info=self.port_info(stack);info['State']['Running']=False
        with self.assertRaises(RuntimeError):published_port(info,1883)
    def test_port_rejects_wrong_project(self):
        stack=Stack('vatiolens-test-abc',self.path.parent)
        info=self.port_info(stack);info['Config']['Labels']['com.docker.compose.project']='other'
        with patch.object(stack,'ids',return_value=['a']),patch.object(stack,'run',return_value=json.dumps([info]).encode()):
            with self.assertRaisesRegex(RuntimeError,'ownership'):stack.port('mosquitto',1883)
    def test_port_rejects_duplicate_service(self):
        stack=Stack('vatiolens-test-abc',self.path.parent)
        with patch.object(stack,'ids',return_value=['a','b']),patch.object(stack,'run',return_value=json.dumps([self.port_info(stack)]).encode()):
            with self.assertRaisesRegex(RuntimeError,'one mosquitto'):stack.port('mosquitto',1883)
    def test_diagnostics_no_secret(self):
        stack=Stack('vatiolens-test-abc',self.path.parent)
        secret=b'private-credential'
        with patch('bootstrap.sp.run',return_value=sp.CompletedProcess([],1,secret,b'no port found '+secret)):
            with self.assertRaisesRegex(RuntimeError,r'compose.port rc=1 category=port-not-found') as ctx:
                stack.compose('--profile','observability','port','mosquitto','1883')
        self.assertNotIn(secret.decode(),str(ctx.exception))
        self.assertIn(secret,stack.log.read_bytes());self.assertEqual(stack.log.stat().st_mode & 0o777,0o600)
        self.assertEqual(failure_kind(b'secret unknown error'),'unclassified')
    def bind_fixture(self):
        here=self.path.parent/'standalone-sql';here.mkdir()
        for rel in PUBLIC_BINDS:
            p=here/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('public configuration');p.chmod(0o600)
        (here/'.env').write_text('private');(here/'.env').chmod(0o600)
        auth=here/'.mqtt-auth';auth.mkdir(mode=0o700)
        (auth/'passwords').write_text('private hash');(auth/'passwords').chmod(0o640)
        return here
    def test_restrictive_umask_public_binds(self):
        here=self.bind_fixture();normalize_bind_assets(here)
        for rel in PUBLIC_BINDS:self.assertEqual((here/rel).stat().st_mode & 0o777,0o644)
        self.assertEqual((here/'.env').stat().st_mode & 0o777,0o600)
        self.assertEqual((here/'.mqtt-auth/passwords').stat().st_mode & 0o777,0o640)
        normalize_bind_assets(here)
    def test_public_bind_symlink_rejected_before_changes(self):
        here=self.bind_fixture();p=here/'mosquitto.acl';p.unlink();p.symlink_to(here/'.env')
        with self.assertRaises(RuntimeError):normalize_bind_assets(here)
        self.assertEqual((here/'.env').stat().st_mode & 0o777,0o600)
        self.assertEqual((here/'mosquitto.conf').stat().st_mode & 0o777,0o600)
    def test_broker_file_probe_uses_real_uid_and_readonly(self):
        stack=Stack('vatiolens-test-abc',self.bind_fixture())
        with patch.object(stack,'run',return_value=b'') as run:
            stack.probe_broker_files()
        args=run.call_args.args[0]
        self.assertIn('1883:1883',args);self.assertIn('none',args)
        self.assertEqual(sum(a.endswith(':ro') for a in args),3)
        self.assertIn('test -r /mosquitto/config/vatiolens.passwd',args[-1])
    def test_broker_readiness_authenticated(self):
        stack=Stack('vatiolens-test-abc',self.path.parent);stack.values=self.values
        with patch.object(stack,'port',return_value=49152),patch('bootstrap.MQTT') as mqtt:
            client=mqtt.return_value.__enter__.return_value;client.connect.return_value=0
            stack.wait_broker()
            client.connect.assert_called_once_with('vatiolens-grid',self.values['MQTT_GRID_PASSWORD'])
    def test_broker_readiness_timeout(self):
        stack=Stack('vatiolens-test-abc',self.path.parent);stack.values=self.values
        with self.assertRaisesRegex(RuntimeError,'AUTH_READY timeout'):stack.wait_broker(seconds=0)
    def test_failure_category_health_and_permission(self):
        self.assertEqual(failure_kind(b'application not healthy after 3m0s'),'unhealthy')
        self.assertEqual(failure_kind(b'Error: Unable to open config file'),'permission-denied')
    def test_failure_snapshot_preserves_private_diagnostics(self):
        stack=Stack('vatiolens-test-abc',self.path.parent)
        info={'Config':{'Labels':{'com.docker.compose.service':'mosquitto'}},'State':{'Status':'restarting','ExitCode':1},'RestartCount':3}
        with patch.object(stack,'own'),patch.object(stack,'ids',return_value=['cid']),patch.object(stack,'run',return_value=json.dumps([info]).encode()),patch('bootstrap.sp.run',return_value=sp.CompletedProcess([],0,b'',b'Unable to open config file PRIVATE')):
            stack.failure_snapshot()
        self.assertIn(b'PRIVATE',stack.log.read_bytes());self.assertEqual(stack.log.stat().st_mode & 0o777,0o600)
    def test_compose_uses_canonical_sources(self):
        s=(Path(__file__).parent/'compose.yaml').read_text()
        self.assertNotIn('influxdb',s);self.assertNotIn('telegraf',s);self.assertNotIn('container_name:',s)
        self.assertIn('deploy/timescaledb/Dockerfile',s);self.assertIn('../grafana-sql/energy.json',s)
        self.assertEqual(s.count('127.0.0.1:${'),3)

if __name__=='__main__':unittest.main()
