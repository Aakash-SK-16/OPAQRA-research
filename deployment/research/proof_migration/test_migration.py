"""Offline checks against the migrated clients and real V2 verifier."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from opaqra_core.proof import StagedRequestSigner, ResourceRequestVerifier, RequestSigner

ROUTES = {'/stage/hr/start':'HR_SERVICE','/stage/hr/execute':'HR_SERVICE',
          '/stage/payroll/execute':'PAYROLL_SERVICE','/stage/notification/execute':'NOTIFICATION_SERVICE',
          '/stage/notification/receipt':'NOTIFICATION_SERVICE'}


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = Ed25519PrivateKey.generate()
        lab = self.root / '.opaqra_lab'
        lab.mkdir()
        (lab/'agent_private.pem').write_bytes(self.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        self.signer = StagedRequestSigner(self.key)
        self.verifiers = {role:ResourceRequestVerifier(self.key.public_key(), self.root/(role+'.db'), role) for role in set(ROUTES.values())}

    def test_routes(self):
        for route, role in ROUTES.items():
            with self.subTest(route=route):
                headers = self.signer.sign('POST', route, b'{}')
                self.assertEqual(headers['X-Opaqra-Resource'], role)
                for other, verifier in self.verifiers.items():
                    self.assertEqual(verifier.verify('POST',route,b'{}',headers)[0],other==role)

    def test_unknown_routes(self):
        for route in ('/workflow/execute','/internal/inbox','/stage/hr/start?x=1','/stage/hr/start/'):
            with self.assertRaises(ValueError): self.signer.sign('POST',route,b'{}')
        with self.assertRaises(ValueError): self.signer.sign('GET','/stage/hr/start',b'{}')

    def test_legacy_rejected(self):
        path='/stage/hr/start'
        headers=RequestSigner(self.key).sign('POST',path,b'{}')
        self.assertFalse(self.verifiers['HR_SERVICE'].verify('POST',path,b'{}',headers)[0])

    def check_client(self, filename, isolated):
        spec=importlib.util.spec_from_file_location('migration_test_client',ROOT/filename)
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with patch.object(module,'ROOT',self.root):
            client=module.StagedWorkflowClient({'synthetic':True})
        transport = client.session if isolated else module.requests
        response=Mock(status_code=200); response.json.return_value={'synthetic':True}
        with patch.object(transport,'post',return_value=response) as post:
            for stage,path,port in [('start','/stage/hr/start',8111),('hr','/stage/hr/execute',8111),('payroll','/stage/payroll/execute',8112),('notification','/stage/notification/execute',8113)]:
                self.assertEqual(client.request(stage,None if stage=='start' else 'synthetic')[0],200)
                args,kwargs=post.call_args
                host=ROUTES[path].split('_')[0].lower() if isolated else '127.0.0.1'
                self.assertEqual(args[0],f'http://{host}:{port}{path}')
                self.assertIs(kwargs['allow_redirects'],False)
                self.assertTrue(self.verifiers[ROUTES[path]].verify('POST',path,kwargs['data'],kwargs['headers'])[0])
        if isolated: client.session.close()

    def test_host_sdk(self): self.check_client('sdk/staged_client.py',False)
    def test_isolated_sdk(self): self.check_client('deployment/isolated-agent/staged_client.py',True)

if __name__=='__main__': unittest.main(verbosity=2)
