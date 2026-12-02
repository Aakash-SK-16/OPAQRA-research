import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from ledger import init_keys, seal, verify, LedgerError

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / 'state'
        self.keys = self.root / 'keys'
        self.cp = self.root / 'checkpoint.json'
        init_keys(self.keys)
        for role in ('hr','payroll','notification'):
            path = self.state / role / 'security_trace.db'
            path.parent.mkdir(parents=True)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE security_events(event_id TEXT PRIMARY KEY, resource TEXT, event_type TEXT, endpoint TEXT, http_status INTEGER, latency_ms REAL, recorded_at REAL)')
                db.execute('INSERT INTO security_events VALUES(?,?,?,?,?,?,?)', ('event-1', role.upper()+'_SERVICE', 'STAGE_COMPLETED', '/stage/'+role+'/execute', 200, 1.23, 123.0))
        seal(self.state, self.keys, self.cp)

    def edit(self, sql):
        with closing(sqlite3.connect(self.state/'hr/security_trace.db')) as db, db:
            db.execute(sql)

    def check(self):
        return verify(self.state, self.keys, self.cp)

    def test_valid(self):
        self.assertEqual(self.check()['resources']['hr']['sealed'], 1)

    def test_append(self):
        self.edit("INSERT INTO security_events VALUES('event-2','HR_SERVICE','PROOF_REJECTED','/stage/hr/start',401,2,124)")
        self.assertEqual(self.check()['resources']['hr']['unsealed'], 1)
        new = self.root/'next.json'
        seal(self.state, self.keys, new, self.cp)
        self.assertEqual(verify(self.state,self.keys,new)['resources']['hr']['unsealed'], 0)

    def test_modify(self):
        self.edit('UPDATE security_events SET http_status=403')
        with self.assertRaises(LedgerError): self.check()

    def test_delete(self):
        self.edit('DELETE FROM security_events')
        with self.assertRaises(LedgerError): self.check()

    def test_replace(self):
        self.edit("UPDATE security_events SET event_id='different'")
        with self.assertRaises(LedgerError): self.check()

    def test_signature(self):
        doc=json.loads(self.cp.read_text()); doc['payload']['resources']['hr']['count']=0
        self.cp.write_text(json.dumps(doc))
        with self.assertRaises(LedgerError): self.check()

    def test_wrong_key(self):
        other=self.root/'other'; init_keys(other)
        with self.assertRaises(LedgerError): verify(self.state,other,self.cp)

    def test_missing_registry(self):
        (self.state/'payroll/security_trace.db').unlink()
        with self.assertRaises(LedgerError): self.check()

    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError): seal(self.state,self.keys,self.cp)

    def test_no_key_replacement(self):
        with self.assertRaises(LedgerError): init_keys(self.keys)

    def test_read_only(self):
        path=self.state/'hr/security_trace.db'; before=path.read_bytes(); self.check(); self.assertEqual(before,path.read_bytes())

    def test_no_private_key_required_to_verify(self):
        (self.keys/'audit_private.pem').unlink(); self.check()

    def test_no_seal_after_tamper(self):
        self.edit('UPDATE security_events SET latency_ms=9')
        with self.assertRaises(LedgerError): seal(self.state,self.keys,self.root/'next.json',self.cp)
        self.assertFalse((self.root/'next.json').exists())

if __name__=='__main__': unittest.main(verbosity=2)
