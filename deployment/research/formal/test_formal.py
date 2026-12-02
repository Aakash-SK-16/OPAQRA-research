"""Finite-model checks and concrete source-level probes; all state is disposable."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import unittest
import sqlite3
from contextlib import closing
from tempfile import TemporaryDirectory
from unittest.mock import patch
from model import run_models
from opaqra_core.stage_bound import BoundedStageRegistry, BudgetExceeded
from opaqra_core.handoff import ResourceIdentity, HandoffEngine
from opaqra_core.proof import ResourceRequestSigner, ResourceRequestVerifier
from opaqra_core.completion_receipt import receipt, canonical, digest
from opaqra_core.key import CapabilityIssuer
from deployment.research.capability.admission import CapabilityAdmission
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException


def rows(path, sql):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(sql).fetchall()


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def test_normal_models(self):
        r=run_models()
        for name in ('workflow','quota','capability_prototype'):
            self.assertEqual(r[name]['violations'],{})
        self.assertIn('successful_workflow',r['workflow']['witnesses'])
        self.assertIn('fourth_after_window',r['quota']['witnesses'])

    def test_negative_controls(self):
        r=run_models()['negative_controls']
        for mutant, prop in [('reconsume','at_most_one_admission_per_stage'),('early_receipt','receipt_requires_completion'),('no_budget','rolling_budget_never_exceeded'),('reuse_capability','at_most_one_capability_admission')]:
            self.assertIn(prop,r[mutant]['violations'])

    def test_recovery_witnesses(self):
        w=run_models()['workflow']['witnesses']
        self.assertIn('handoff_replay_committed_but_stage_absent',w)
        self.assertIn('successor_exists_but_reference_lost',w)

    def test_actual_handoff_commit_gap(self):
        # Deliberately stop between two actual core calls, not a real crash.
        hr=ResourceIdentity('HR_SERVICE'); pay=ResourceIdentity('PAYROLL_SERVICE')
        send=HandoffEngine(hr,self.root/'sender.db'); receive=HandoffEngine(pay,self.root/'replay.db')
        reg=BoundedStageRegistry(self.root/'stage.db','PAYROLL_SERVICE')
        envelope=send.seal('PAYROLL_SERVICE',pay.encryption_public_key(),'w','calculate_bonus',{'employees':['synthetic']})
        args=(envelope,hr.signing_public_key(),'HR_SERVICE','w','calculate_bonus')
        self.assertEqual(receive.open(*args),{'employees':['synthetic']})
        self.assertEqual(rows(self.root/'replay.db','SELECT COUNT(*) FROM consumed_handoffs'),[(1,)])
        self.assertEqual(rows(reg.db_path,'SELECT COUNT(*) FROM stages'),[(0,)])
        reopened=HandoffEngine(pay,self.root/'replay.db')
        with self.assertRaisesRegex(ValueError,'replay'):
            reopened.open(*args)
        self.assertEqual(rows(reg.db_path,'SELECT COUNT(*) FROM stages'),[(0,)])

    def test_actual_quota_and_cutoff(self):
        reg=BoundedStageRegistry(self.root/'bound.db','HR_SERVICE')
        with patch('time.time',return_value=1000):
            for i in range(3):
                ref=reg.issue(str(i),'ticket','AGENT001',{},1300)
                self.assertEqual(reg.consume(ref,str(i),'ticket','AGENT001'),{})
                reg.complete(str(i))
        with patch('time.time',return_value=1299):
            ref=reg.issue('4','ticket','AGENT001',{},1500)
            with self.assertRaises(BudgetExceeded): reg.consume(ref,'4','ticket','AGENT001')
            self.assertEqual(rows(reg.db_path,"SELECT status FROM stages WHERE workflow_id='4'"),[('READY',)])
        with patch('time.time',return_value=1300):
            self.assertEqual(reg.consume(ref,'4','ticket','AGENT001'),{})
        self.assertEqual(rows(reg.db_path,'SELECT COUNT(*) FROM bound_admissions'),[(4,)])

    def test_actual_scope_and_replay(self):
        reg=BoundedStageRegistry(self.root/'scope.db','HR_SERVICE')
        with patch('time.time',return_value=1000):
            ref=reg.issue('w','t','AGENT001',{'synthetic':True},1300)
            for args in [(ref,'other','t','AGENT001'),(ref,'w','other','AGENT001'),(ref,'w','t','other'),('wrong','w','t','AGENT001')]:
                with self.assertRaises(ValueError): reg.consume(*args)
            self.assertEqual(rows(reg.db_path,'SELECT COUNT(*) FROM bound_admissions'),[(0,)])
            self.assertEqual(reg.consume(ref,'w','t','AGENT001'),{'synthetic':True})
            with self.assertRaises(ValueError): reg.consume(ref,'w','t','AGENT001')
        self.assertEqual(rows(reg.db_path,'SELECT COUNT(*) FROM bound_admissions'),[(1,)])

    def test_actual_atomic_outbox_and_receipt(self):
        reg=BoundedStageRegistry(self.root/'notif.db','NOTIFICATION_SERVICE')
        ticket={'synthetic':'ticket'}; claims={'workflow_id':'w','principal':'AGENT001'}
        th=digest(canonical(ticket)); key=Ed25519PrivateKey.generate()
        with patch('time.time',return_value=1000):
            ref=reg.issue('w',th,'AGENT001',{},1300); reg.consume(ref,'w',th,'AGENT001')
            with self.assertRaises(HTTPException) as err: receipt(reg.db_path,key,ticket,claims,ref)
            self.assertEqual(err.exception.status_code,403)
            item={'employee_id':'synthetic1','recipient':'example@example.com','message':'test'}
            with self.assertRaises(sqlite3.IntegrityError): reg.complete('w',[item,item])
            self.assertEqual(rows(reg.db_path,'SELECT status FROM stages'),[('PROCESSING',)])
            self.assertEqual(rows(reg.db_path,'SELECT COUNT(*) FROM outbox'),[(0,)])
            reg.complete('w',[item,dict(item,employee_id='synthetic2')])
            result=receipt(reg.db_path,key,ticket,claims,ref)
            key.public_key().verify(bytes.fromhex(result['signature']),canonical(result['payload']))
            self.assertEqual(rows(reg.db_path,'SELECT COUNT(*) FROM outbox'),[(2,)])
            self.assertEqual(rows(reg.db_path,'SELECT status FROM stages'),[('COMPLETED',)])
            with self.assertRaises(HTTPException) as err: receipt(reg.db_path,key,ticket,dict(claims,principal='other'),ref)
            self.assertEqual(err.exception.status_code,403)

    def test_actual_proof_recipient_and_replay(self):
        key=Ed25519PrivateKey.generate(); path='/synthetic'; body=b'{}'
        a=ResourceRequestVerifier(key.public_key(),self.root/'hr.db','HR_SERVICE')
        b=ResourceRequestVerifier(key.public_key(),self.root/'pay.db','PAYROLL_SERVICE')
        h=ResourceRequestSigner(key,'HR_SERVICE').sign('POST',path,body)
        self.assertFalse(b.verify('POST',path,body,h)[0])
        self.assertFalse(a.verify('POST',path,b'{"changed":true}',h)[0])
        self.assertTrue(a.verify('POST',path,body,h)[0])
        a=ResourceRequestVerifier(key.public_key(),self.root/'hr.db','HR_SERVICE')
        self.assertFalse(a.verify('POST',path,body,h)[0])

    def test_actual_capability_admission(self):
        issuer=CapabilityIssuer(); path=self.root/'cap.db'
        gate=CapabilityAdmission.provision(path,issuer.public_key(),'HR_SERVICE')
        cap=issuer.issue('AGENT001','HR_SERVICE','synthetic','op','check')
        args=dict(authenticated_agent='AGENT001',employee_id='synthetic',operation_id='op',function='check')
        self.assertTrue(gate.admit(cap,**args)['authorized'])
        gate=CapabilityAdmission(path,issuer.public_key(),'HR_SERVICE')
        self.assertFalse(gate.admit(cap,**args)['authorized'])
        self.assertEqual(rows(path,'SELECT COUNT(*) FROM admissions'),[(1,)])

if __name__=='__main__': unittest.main(verbosity=2)
