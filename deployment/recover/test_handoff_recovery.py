import json, sqlite3, tempfile, time, unittest, uuid
from contextlib import closing
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from recover_handoff import rotate, read_state, canonical, digest, sign

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.wid=str(uuid.uuid4()); self.now=time.time()
        self.admin=Ed25519PrivateKey.generate(); self.pub=self.admin.public_key()
        self.agent=Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
        self.ticket=sign(self.admin,{'protocol':'OPAQRA-STAGED-V1','workflow_id':self.wid,'principal':'AGENT001','department':'Engineering','operation':'prepare_bonus_notifications','bonus_percent':10,'agent_key_fingerprint':digest(self.agent),'issued_at':self.now-1,'expires_at':self.now+300})
        self.hrref='opq_stage_hr'; self.old='opq_stage_old'; self.bundle=self.root/'bundle.json'
        for role in ('hr','payroll','notification'):
            (self.root/role).mkdir()
            with closing(sqlite3.connect(self.root/role/'stages.db')) as c, c:
                c.executescript('CREATE TABLE stages(workflow_id TEXT PRIMARY KEY,status TEXT,expires_at REAL,reference_hash TEXT,ticket_hash TEXT,principal TEXT,payload TEXT); CREATE TABLE bound_admissions(workflow_id TEXT); CREATE TABLE outbox(workflow_id TEXT,status TEXT);')
                if role!='notification':
                    c.execute('INSERT INTO stages VALUES (?,?,?,?,?,?,?)',(self.wid,'COMPLETED' if role=='hr' else 'READY',self.now+120,digest((self.hrref if role=='hr' else self.old).encode()),digest(canonical(self.ticket)),'AGENT001','{}' if role=='hr' else '{"synthetic":true}'))
                if role=='hr': c.execute('INSERT INTO bound_admissions VALUES (?)',(self.wid,))
    def change(self,role,sql,args=()):
        with closing(sqlite3.connect(self.root/role/'stages.db')) as c,c: c.execute(sql,args)
    def run_rotate(self): return rotate(self.root,self.ticket,self.hrref,self.admin,self.pub,self.agent,self.bundle,self.now)
    def test_success(self):
        before=read_state(self.root,'payroll',self.wid); hr=read_state(self.root,'hr',self.wid)
        ref=self.run_rotate(); after=read_state(self.root,'payroll',self.wid)
        self.assertNotEqual(before[0][2],after[0][2]); self.assertEqual(after[0][2],digest(ref.encode()))
        self.assertEqual(before[0][:2],after[0][:2]); self.assertEqual(before[0][3:],after[0][3:]); self.assertEqual(before[1:],after[1:]); self.assertEqual(hr,read_state(self.root,'hr',self.wid))
        b=json.loads(self.bundle.read_text()); self.pub.verify(bytes.fromhex(b['receipt']['signature']),canonical(b['receipt']['payload']))
        with closing(sqlite3.connect(self.root/'payroll/stages.db')) as c:
            self.assertEqual(c.execute('SELECT payload FROM stages').fetchone()[0],'{"synthetic":true}')
    def test_repeated(self):
        self.run_rotate(); self.bundle=self.root/'second.json'
        with self.assertRaises(ValueError): self.run_rotate()
    def test_uncertain_hr(self):
        self.change('hr',"UPDATE stages SET status='UNCONFIRMED'")
        with self.assertRaises(ValueError): self.run_rotate()
    def test_payroll_processing(self):
        self.change('payroll',"UPDATE stages SET status='PROCESSING'")
        with self.assertRaises(ValueError): self.run_rotate()
    def test_admission(self):
        self.change('payroll','INSERT INTO bound_admissions VALUES (?)',(self.wid,))
        with self.assertRaises(ValueError): self.run_rotate()
    def test_downstream(self):
        self.change('notification','INSERT INTO outbox VALUES (?,?)',(self.wid,'PENDING'))
        with self.assertRaises(ValueError): self.run_rotate()
    def test_wrong_reference(self):
        self.hrref='wrong'
        with self.assertRaises(ValueError): self.run_rotate()
    def test_expired(self):
        self.change('payroll','UPDATE stages SET expires_at=?',(self.now-1,))
        with self.assertRaises(ValueError): self.run_rotate()
    def test_bundle_collision(self):
        self.bundle.write_text('existing'); before=read_state(self.root,'payroll',self.wid)
        with self.assertRaises(FileExistsError): self.run_rotate()
        self.assertEqual(before,read_state(self.root,'payroll',self.wid))

if __name__=='__main__': unittest.main(verbosity=2)
