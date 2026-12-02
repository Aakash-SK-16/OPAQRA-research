"""Local synthetic failure-state tests; never touches live deployment state."""
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from reconcile import scan, ROLES

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for role in ROLES:
            p = self.root / role
            p.mkdir()
            with closing(sqlite3.connect(p / 'stages.db')) as c, c:
                c.executescript('''CREATE TABLE stages(workflow_id TEXT PRIMARY KEY,status TEXT,expires_at REAL);
                    CREATE TABLE bound_admissions(workflow_id TEXT PRIMARY KEY);
                    CREATE TABLE outbox(workflow_id TEXT, employee_id TEXT, recipient TEXT, message TEXT, status TEXT);''')
    def add(self, role, status, expires=200, admitted=False, outbox=False):
        with closing(sqlite3.connect(self.root / role / 'stages.db')) as c, c:
            c.execute('INSERT INTO stages VALUES (?,?,?)', ('demo', status, expires))
            if admitted: c.execute('INSERT INTO bound_admissions VALUES (?)', ('demo',))
            if outbox: c.execute('INSERT INTO outbox VALUES (?,?,?,?,?)', ('demo','EMP001','private@example.com','secret payload','PENDING'))
    def result(self, expected):
        r = scan(self.root, now=100)
        self.assertTrue(r['complete_snapshot'])
        self.assertEqual(r['summary'], {expected:1})
        return r
    def test_completed(self):
        for role in ROLES: self.add(role,'COMPLETED',admitted=True,outbox=role=='notification')
        r=self.result('COMPLETED')
        self.assertEqual(r['workflows'][0]['outbox_counts'], {'PENDING':1})
        self.assertNotIn('private@example.com',str(r)); self.assertNotIn('secret payload',str(r))
    def test_hr_waiting(self):
        self.add('hr','READY'); self.result('WAITING')
    def test_payroll_waiting(self):
        self.add('hr','COMPLETED',admitted=True); self.add('payroll','READY'); self.result('WAITING')
    def test_expired(self):
        self.add('hr','READY',expires=100); self.result('EXPIRED')
    def test_crash_before_handoff(self):
        self.add('hr','PROCESSING',admitted=True); self.result('UNCERTAIN')
    def test_lost_ack(self):
        self.add('hr','UNCONFIRMED',admitted=True); self.add('payroll','READY'); self.result('UNCERTAIN')
    def test_missing_successor(self):
        self.add('hr','COMPLETED',admitted=True); self.result('INCONSISTENT')
    def test_orphan_downstream(self):
        self.add('payroll','READY'); self.result('INCONSISTENT')
    def test_missing_registry(self):
        path=self.root/'hr'/'stages.db'; path.unlink()
        r=scan(self.root,now=100)
        self.assertFalse(r['complete_snapshot']); self.assertIsNone(r['summary']); self.assertFalse(path.exists())
    def test_no_modification(self):
        self.add('hr','READY')
        def hashes(): return [hashlib.sha256((self.root / role / 'stages.db').read_bytes()).hexdigest() for role in ROLES]
        before=hashes(); self.result('WAITING'); self.assertEqual(before,hashes())
    def test_pre_bound_completed(self):
        for role in ROLES: self.add(role,'COMPLETED')
        self.result('COMPLETED')
    def test_outbox_without_completion(self):
        self.add('notification','PROCESSING',admitted=True,outbox=True); self.result('INCONSISTENT')

if __name__ == '__main__': unittest.main(verbosity=2)
