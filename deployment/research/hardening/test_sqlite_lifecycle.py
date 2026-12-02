"""Regression tests for the real RC1 Proof and legacy Bound implementations.
All databases and signing keys are disposable. No live service access.
"""
import sqlite3
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from opaqra_core.proof import RequestSigner, RequestVerifier
from opaqra_core.bound import DisclosureGuard

CONNECT = sqlite3.connect


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.key = Ed25519PrivateKey.generate()
        self.signer = RequestSigner(self.key)
        self.body = b'{"synthetic":true}'
        self.path = '/references'
        self.connections = []

    def connect(self, *args, **kwargs):
        conn = CONNECT(*args, **kwargs)
        self.connections.append(conn)
        return conn

    def verify(self, verifier, headers):
        return verifier.verify('POST', self.path, self.body, headers)[0]

    def headers(self):
        return self.signer.sign('POST', self.path, self.body)

    def check_closed(self):
        self.assertTrue(self.connections)
        for conn in self.connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute('SELECT 1')

    def rows(self, path, sql):
        with closing(CONNECT(path)) as db:
            return db.execute(sql).fetchall()

    def test_proof_closes_on_success_and_replay(self):
        db = self.root / 'nonce.db'
        with patch('sqlite3.connect', side_effect=self.connect):
            verifier = RequestVerifier(self.key.public_key(), db)
            proof = self.headers()
            self.assertTrue(self.verify(verifier, proof))
            self.assertFalse(self.verify(verifier, proof))
        self.check_closed()
        self.assertEqual(self.rows(db, 'SELECT COUNT(*) FROM used_nonces'), [(1,)])

    def test_proof_persists_after_reopen(self):
        db = self.root / 'nonce.db'
        with patch('sqlite3.connect', side_effect=self.connect):
            proof = self.headers()
            self.assertTrue(self.verify(RequestVerifier(self.key.public_key(), db), proof))
            self.assertFalse(self.verify(RequestVerifier(self.key.public_key(), db), proof))
        self.check_closed()

    def test_proof_duplicate_rolls_back_cleanup(self):
        db = self.root / 'nonce.db'
        with patch('sqlite3.connect', side_effect=self.connect):
            verifier = RequestVerifier(self.key.public_key(), db)
            proof = self.headers()
            self.assertTrue(self.verify(verifier, proof))
            with closing(CONNECT(db)) as conn, conn:
                conn.execute('INSERT INTO used_nonces VALUES (?, ?)', ('old', int(time.time())-121))
            self.assertFalse(self.verify(verifier, proof))
        self.check_closed()
        self.assertEqual(self.rows(db, "SELECT COUNT(*) FROM used_nonces WHERE nonce='old'"), [(1,)])

    def test_proof_concurrent_replay(self):
        db = self.root / 'nonce.db'
        verifier = RequestVerifier(self.key.public_key(), db)
        proof = self.headers()
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(lambda _: self.verify(verifier, proof), range(8)))
        self.assertEqual(sum(outcomes), 1)
        self.assertEqual(self.rows(db, 'SELECT COUNT(*) FROM used_nonces'), [(1,)])

    def test_bound_closes_on_allow_and_deny(self):
        db = self.root / 'bound.db'
        scope = ('agent', 'resource', 'record', 'field')
        with patch('sqlite3.connect', side_effect=self.connect):
            guard = DisclosureGuard(db)
            self.assertTrue(guard.authorize(*scope, budget=1)['authorized'])
            self.assertFalse(guard.authorize(*scope, budget=1)['authorized'])
        self.check_closed()
        self.assertEqual(self.rows(db, 'SELECT used_budget FROM disclosure_ledger'), [(1,)])

    def test_bound_persists_after_reopen(self):
        db = self.root / 'bound.db'
        scope = ('agent', 'resource', 'record', 'field')
        with patch('sqlite3.connect', side_effect=self.connect):
            self.assertTrue(DisclosureGuard(db).authorize(*scope, budget=1)['authorized'])
            self.assertFalse(DisclosureGuard(db).authorize(*scope, budget=1)['authorized'])
        self.check_closed()

    def test_bound_rollback_and_close_on_sql_error(self):
        db = self.root / 'bound.db'
        scope = ('agent', 'resource', 'record', 'field')
        with patch('sqlite3.connect', side_effect=self.connect):
            guard = DisclosureGuard(db)
            with closing(CONNECT(db)) as conn, conn:
                conn.execute("CREATE TRIGGER reject_insert BEFORE INSERT ON disclosure_ledger BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                guard.authorize(*scope)
        self.check_closed()
        self.assertEqual(self.rows(db, 'SELECT COUNT(*) FROM disclosure_ledger'), [(0,)])

    def test_bound_concurrent_budget(self):
        db = self.root / 'bound.db'
        guard = DisclosureGuard(db)
        scope = ('agent', 'resource', 'record', 'field')
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(lambda _: guard.authorize(*scope)['authorized'], range(8)))
        self.assertEqual(sum(outcomes), 3)
        self.assertEqual(self.rows(db, 'SELECT used_budget FROM disclosure_ledger'), [(3,)])


if __name__ == '__main__':
    unittest.main(verbosity=2)
