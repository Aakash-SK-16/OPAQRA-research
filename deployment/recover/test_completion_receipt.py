import sys, tempfile, sqlite3, unittest
from contextlib import closing
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from opaqra_core.completion_receipt import receipt, canonical, digest

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name)/'stage.db'
        self.key = Ed25519PrivateKey.generate()
        self.claims = {'workflow_id':'test-workflow','principal':'AGENT001'}
        self.ticket = {'payload':self.claims,'signature':'synthetic'}
        self.ref = 'opq_stage_example'
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE stages(workflow_id, principal, ticket_hash, reference_hash, status)')
            c.execute('INSERT INTO stages VALUES (?,?,?,?,?)', ('test-workflow','AGENT001',digest(canonical(self.ticket)),digest(self.ref.encode()),'COMPLETED'))
    def call(self, ticket=None, claims=None, ref=None):
        return receipt(self.db,self.key,ticket or self.ticket,claims or self.claims,self.ref if ref is None else ref)
    def deny(self, **kwargs):
        with self.assertRaises(HTTPException) as e: self.call(**kwargs)
        self.assertEqual(e.exception.status_code,403)
    def test_signature(self):
        r=self.call(); self.key.public_key().verify(bytes.fromhex(r['signature']),canonical(r['payload']))
        self.assertEqual(r['payload']['status'],'completed')
    def test_repeat_and_read_only(self):
        before=self.db.read_bytes(); self.assertEqual(self.call(),self.call()); self.assertEqual(before,self.db.read_bytes())
    def test_wrong_reference(self): self.deny(ref='opq_stage_other')
    def test_wrong_ticket(self): self.deny(ticket={'payload':self.claims,'signature':'other'})
    def test_wrong_principal(self): self.deny(claims={**self.claims,'principal':'AGENT002'})
    def test_wrong_workflow(self): self.deny(claims={**self.claims,'workflow_id':'other'})
    def test_noncompleted(self):
        for state in ('READY','PROCESSING','UNCONFIRMED'):
            with closing(sqlite3.connect(self.db)) as c, c: c.execute('UPDATE stages SET status=?',(state,))
            self.deny()
    def test_malformed_reference(self):
        with self.assertRaises(HTTPException) as e: self.call(ref='bad')
        self.assertEqual(e.exception.status_code,400)
    def test_payload_allowlist(self):
        self.assertEqual(set(self.call()['payload']), {'protocol','resource','workflow_id','operation','status','notifications','reference_status','ticket_hash','reference_hash'})
if __name__=='__main__': unittest.main(verbosity=2)
