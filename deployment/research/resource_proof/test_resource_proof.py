"""Offline tests of the actual opt-in V2 implementation; no runtime keys or HTTP calls."""
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from opaqra_core.proof import (RequestSigner, RequestVerifier, ResourceRequestSigner,
                               ResourceRequestVerifier, resource_signing_message)


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = Ed25519PrivateKey.generate()
        self.body = b'{"synthetic":true}'
        self.path = '/synthetic/shared-endpoint'
        self.hr = ResourceRequestSigner(self.key, 'HR_SERVICE')
        self.db = self.root / 'hr.db'
        self.verifier = ResourceRequestVerifier(self.key.public_key(), self.db, 'HR_SERVICE')

    def headers(self):
        return self.hr.sign('POST', self.path, self.body)

    def accept(self, headers, verifier=None, method='POST', path=None, body=None):
        return (verifier or self.verifier).verify(method, path or self.path,
                    self.body if body is None else body, headers)[0]

    def count(self, db=None):
        with closing(sqlite3.connect(db or self.db)) as conn:
            return conn.execute('SELECT COUNT(*) FROM used_nonces').fetchone()[0]

    def test_all_recipients(self):
        for resource in ('HR_SERVICE','PAYROLL_SERVICE','NOTIFICATION_SERVICE'):
            with self.subTest(resource=resource):
                signer = ResourceRequestSigner(self.key, resource)
                verifier = ResourceRequestVerifier(self.key.public_key(), self.root / (resource+'.db'), resource)
                self.assertTrue(self.accept(signer.sign('POST', self.path, self.body), verifier))

    def test_recipient_mismatch_same_path(self):
        db = self.root / 'payroll.db'
        other = ResourceRequestVerifier(self.key.public_key(), db, 'PAYROLL_SERVICE')
        proof = self.headers()
        self.assertFalse(self.accept(proof, other))
        changed = dict(proof, **{'X-Opaqra-Resource':'PAYROLL_SERVICE'})
        self.assertFalse(self.accept(changed, other))
        self.assertEqual(self.count(db), 0)
        self.assertTrue(self.accept(proof))

    def test_request_claim_tampering(self):
        proof = self.headers()
        for kw in ({'method':'GET'}, {'path':'/other'}, {'body':b'{}'}):
            self.assertFalse(self.accept(proof, **kw))
        self.assertFalse(self.accept(dict(proof, **{'X-Opaqra-Agent':'AGENT002'})))
        self.assertEqual(self.count(), 0)
        self.assertTrue(self.accept(proof))

    def test_wrong_key(self):
        signer = ResourceRequestSigner(Ed25519PrivateKey.generate(), 'HR_SERVICE')
        self.assertFalse(self.accept(signer.sign('POST', self.path, self.body)))
        self.assertEqual(self.count(), 0)

    def test_legacy_and_no_downgrade(self):
        legacy = RequestSigner(self.key).sign('POST', self.path, self.body)
        self.assertFalse(self.accept(legacy))
        fake = dict(legacy, **{'X-Opaqra-Protocol':'OPAQRA-POP-V2','X-Opaqra-Resource':'HR_SERVICE'})
        self.assertFalse(self.accept(fake))
        self.assertEqual(self.count(), 0)
        old = RequestVerifier(self.key.public_key(), self.db)
        self.assertTrue(self.accept(legacy, old))
        self.assertFalse(self.accept(self.headers(), old))

    def test_existing_nonce_history_retained(self):
        old = RequestVerifier(self.key.public_key(), self.db)
        legacy = RequestSigner(self.key).sign('POST', self.path, self.body)
        self.assertTrue(self.accept(legacy, old))
        with patch('opaqra_core.proof.secrets.token_hex', return_value=legacy['X-Opaqra-Nonce']):
            proof = self.headers()
        self.assertFalse(self.accept(proof))
        self.assertEqual(self.count(), 1)

    def test_replay_after_reopen(self):
        proof = self.headers()
        self.assertTrue(self.accept(proof))
        reopened = ResourceRequestVerifier(self.key.public_key(), self.db, 'HR_SERVICE')
        self.assertFalse(self.accept(proof, reopened))
        self.assertEqual(self.count(), 1)

    def test_concurrent_replay(self):
        proof = self.headers()
        with ThreadPoolExecutor(max_workers=8) as pool:
            result = list(pool.map(lambda _: self.accept(proof), range(8)))
        self.assertEqual(sum(result), 1)
        self.assertEqual(self.count(), 1)

    def test_expiry_and_future(self):
        import time
        now = int(time.time())
        for offset in (-31,31):
            with patch('opaqra_core.proof.time.time', return_value=now+offset):
                proof = self.headers()
            with patch('opaqra_core.proof.time.time', return_value=now):
                self.assertFalse(self.accept(proof))
        self.assertEqual(self.count(), 0)

    def test_case_insensitive_and_duplicates(self):
        proof = self.headers()
        duplicate = dict(proof, **{'x-opaqra-resource':'HR_SERVICE'})
        self.assertFalse(self.accept(duplicate))
        self.assertTrue(self.accept({k.lower():v for k,v in proof.items()}))

    def test_malformed_claims(self):
        proof = self.headers()
        for field,value in [('X-Opaqra-Nonce','g'*64),('X-Opaqra-Timestamp','+1'),
                            ('X-Opaqra-Signature','00'),('X-Opaqra-Protocol','OPAQRA-POP-V1')]:
            self.assertFalse(self.accept(dict(proof, **{field:value})))
        self.assertEqual(self.count(), 0)

    def test_unknown_resource(self):
        with self.assertRaises(ValueError):
            ResourceRequestSigner(self.key, 'UNKNOWN')
        with self.assertRaises(ValueError):
            ResourceRequestVerifier(self.key.public_key(), self.db, 'UNKNOWN')

    def test_storage_failure_closed(self):
        proof = self.headers()
        with patch('opaqra_core.proof.sqlite3.connect', side_effect=sqlite3.OperationalError('synthetic failure')):
            self.assertFalse(self.accept(proof))
        self.assertEqual(self.count(), 0)
        self.assertTrue(self.accept(proof))

if __name__ == '__main__':
    unittest.main(verbosity=2)
