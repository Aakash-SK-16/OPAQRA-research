import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from deployment.ledger import ledger, trust
from monitoring import recover_ledger_monitor as monitor

class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root = Path(tmp.name); self.keys = root/'keys'; self.state = root/'state'
        ledger.init_keys(self.keys)
        for role in ledger.ROLES:
            p=self.state/role/'security_trace.db'; p.parent.mkdir(parents=True)
            with closing(sqlite3.connect(p)) as db, db:
                db.execute('CREATE TABLE security_events(event_id TEXT,resource TEXT,event_type TEXT,endpoint TEXT,http_status INTEGER,latency_ms REAL,recorded_at REAL)')
                db.execute('INSERT INTO security_events VALUES(?,?,?,?,?,?,?)',('event',role,'TEST','/test',200,1.0,1.0))
        self.name='checkpoint-001.json'; self.cp=trust.checkpoint_path(self.keys,self.name)
        ledger.seal(self.state,self.keys,self.cp)
        self.fp=ledger.fingerprint(ledger.public_key(self.keys))
    def pin(self): return trust.enroll(self.state,self.keys,self.name,self.fp)
    def view(self):
        with patch.multiple(monitor,STATE=self.state,KEYS=self.keys): return monitor.ledger_view()
    def test_unconfigured(self): self.assertEqual(self.view()['status'],'UNCONFIGURED')
    def test_public_only(self):
        self.pin(); (self.keys/'audit_private.pem').unlink()
        self.assertEqual(self.view()['status'],'VERIFIED_PREFIX')
    def test_wrong_identity(self):
        with self.assertRaises(ledger.LedgerError): trust.enroll(self.state,self.keys,self.name,'0'*64)
        self.assertFalse((self.keys/'trust.json').exists())
    def test_no_overwrite(self):
        self.pin()
        with self.assertRaises(ledger.LedgerError): self.pin()
    def test_checkpoint_substitution(self):
        self.pin(); other=trust.checkpoint_path(self.keys,'checkpoint-other.json')
        ledger.seal(self.state,self.keys,other,self.cp); self.cp.write_bytes(other.read_bytes())
        self.assertEqual(self.view()['status'],'VERIFICATION_FAILED')
    def test_trace_tampering(self):
        self.pin()
        with closing(sqlite3.connect(self.state/'hr/security_trace.db')) as db,db: db.execute('UPDATE security_events SET http_status=500')
        self.assertEqual(self.view()['status'],'VERIFICATION_FAILED')
    def test_advance(self):
        prior=self.pin()
        with closing(sqlite3.connect(self.state/'hr/security_trace.db')) as db,db: db.execute("INSERT INTO security_events VALUES('new','hr','TEST','/test',401,1.0,2.0)")
        self.assertEqual(self.view()['resources']['hr']['unsealed'],1)
        new='checkpoint-002.json'; ledger.seal(self.state,self.keys,trust.checkpoint_path(self.keys,new),self.cp)
        after=trust.enroll(self.state,self.keys,new,self.fp,True)
        self.assertNotEqual(prior['digest'],after['digest']); self.assertEqual(self.view()['resources']['hr']['sealed'],2)
    def test_unlinked(self):
        prior=self.pin(); new='checkpoint-002.json'; ledger.seal(self.state,self.keys,trust.checkpoint_path(self.keys,new))
        with self.assertRaises(ledger.LedgerError): trust.enroll(self.state,self.keys,new,self.fp,True)
        self.assertEqual(trust.read_pin(self.keys),prior)
    def test_path(self):
        with self.assertRaises(ledger.LedgerError): trust.checkpoint_path(self.keys,'../checkpoint-001.json')
    def test_invalid_pin(self):
        self.pin(); (self.keys/'trust.json').write_text('{}')
        self.assertEqual(self.view()['status'],'VERIFICATION_FAILED')
if __name__=='__main__': unittest.main(verbosity=2)
