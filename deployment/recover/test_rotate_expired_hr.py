import json
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from rotate_expired_hr import rotate, canonical, digest, connect

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.wid=str(uuid.uuid4()); self.admin=Ed25519PrivateKey.generate()
        self.agent=Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
        self.bundle=self.root/'bundle.json'
        for role in ('hr','payroll','notification'):
            (self.root/role).mkdir()
            with closing(sqlite3.connect(self.root/role/'stages.db')) as c, c:
                c.executescript('''CREATE TABLE stages(workflow_id TEXT PRIMARY KEY, reference_hash TEXT UNIQUE NOT NULL, ticket_hash TEXT NOT NULL, principal TEXT NOT NULL, payload TEXT NOT NULL, expires_at REAL NOT NULL,status TEXT NOT NULL); CREATE TABLE bound_admissions(workflow_id TEXT PRIMARY KEY); CREATE TABLE outbox(workflow_id TEXT);''')
        self.write('hr','INSERT INTO stages VALUES (?,?,?,?,?,?,?)',(self.wid,'oldref','oldticket','AGENT001','{}',99,'READY'))
    def write(self,role,sql,args=()):
        with closing(connect(self.root,role,'rw')) as c,c: c.execute(sql,args)
    def read(self,sql):
        with closing(connect(self.root,'hr')) as c: return c.execute(sql).fetchall()
    def rotate(self,pub=None):
        return rotate(self.root,self.wid,self.admin,pub or self.admin.public_key(),self.agent,self.bundle,now=100)
    def test_success(self):
        rid=self.rotate(); b=json.loads(self.bundle.read_text()); r=b['receipt']['payload']
        self.assertEqual(r['recovery_id'],rid); self.assertEqual(b['ticket']['payload']['workflow_id'],self.wid)
        self.assertEqual(self.read('SELECT reference_hash,ticket_hash,expires_at,status FROM stages'),[(digest(b['reference'].encode()),digest(canonical(b['ticket'])),220,'READY')]); self.assertEqual(self.read('SELECT COUNT(*) FROM bound_admissions'),[(0,)])
        self.assertEqual(self.read('SELECT COUNT(*) FROM recovery_receipts'),[(1,)])
        self.assertEqual(self.bundle.stat().st_mode & 0o777,0o600)
        for x in (b['receipt'],b['ticket']): self.admin.public_key().verify(bytes.fromhex(x['signature']),canonical(x['payload']))
    def test_repeat(self):
        self.rotate(); self.bundle=self.root/'second.json'
        with self.assertRaises(ValueError): self.rotate()
        self.assertFalse(self.bundle.exists())
    def test_active(self):
        self.write('hr','UPDATE stages SET expires_at=101')
        with self.assertRaises(ValueError): self.rotate()
    def test_completed(self):
        self.write('hr',"UPDATE stages SET status='COMPLETED'")
        with self.assertRaises(ValueError): self.rotate()
    def test_uncertain(self):
        self.write('hr',"UPDATE stages SET status='PROCESSING'")
        with self.assertRaises(ValueError): self.rotate()
    def test_admission(self):
        self.write('hr','INSERT INTO bound_admissions VALUES (?)',(self.wid,))
        with self.assertRaises(ValueError): self.rotate()
    def test_downstream(self):
        self.write('payroll','INSERT INTO stages VALUES (?,?,?,?,?,?,?)',(self.wid,'another','ticket','AGENT001','{}',99,'READY'))
        with self.assertRaises(ValueError): self.rotate()
    def test_outbox(self):
        self.write('notification','INSERT INTO outbox VALUES (?)',(self.wid,))
        with self.assertRaises(ValueError): self.rotate()
    def test_missing_db(self):
        (self.root/'payroll/stages.db').unlink()
        with self.assertRaises(sqlite3.Error): self.rotate()
        self.assertFalse((self.root/'payroll/stages.db').exists())
    def test_wrong_key(self):
        from cryptography.exceptions import InvalidSignature
        with self.assertRaises(InvalidSignature): self.rotate(Ed25519PrivateKey.generate().public_key())
        self.assertEqual(self.read('SELECT reference_hash FROM stages'),[('oldref',)])
    def test_bundle_collision(self):
        self.bundle.write_text('existing')
        with self.assertRaises(FileExistsError): self.rotate()
        self.assertEqual(self.read('SELECT reference_hash FROM stages'),[('oldref',)])
        self.assertEqual(self.bundle.read_text(),'existing')

if __name__=='__main__': unittest.main(verbosity=2)
