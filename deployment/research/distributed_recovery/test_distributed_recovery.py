import copy
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opaqra_core.handoff import ResourceIdentity,HandoffEngine,canonical
from opaqra_core.stage_bound import BoundedStageRegistry
from opaqra_core.proof import ResourceRequestSigner,RequestSigner
from deployment.research.atomic_handoff.receiver import AtomicReceiver
from deployment.research.distributed_recovery.adapter import render_api,install_recovery
from deployment.research.distributed_recovery.reconcile import reconcile_hr,connect,state
from deployment.research.reference_delivery.recovery import digest

ROOT=Path(__file__).resolve().parents[3]
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        for role in ('hr','payroll','notification'):(self.root/role).mkdir()
        self.hr=ResourceIdentity('HR_SERVICE');self.pay=ResourceIdentity('PAYROLL_SERVICE');self.notif=ResourceIdentity('NOTIFICATION_SERVICE')
        self.admin=Ed25519PrivateKey.generate();self.agent=Ed25519PrivateKey.generate()
        self.pub=self.agent.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
        self.h=BoundedStageRegistry(self.root/'hr/stages.db','HR_SERVICE')
        self.p=AtomicReceiver.create(self.root/'payroll/stages.db',self.pay,self.hr.signing_public_key())
        self.n=AtomicReceiver.create(self.root/'notification/stages.db',self.notif,self.pay.signing_public_key())
        now=time.time();claims={'protocol':'OPAQRA-STAGED-V1','principal':'AGENT001','department':'Engineering','operation':'prepare_bonus_notifications','bonus_percent':10,'agent_key_fingerprint':digest(self.pub),'workflow_id':'wf','issued_at':now,'expires_at':now+300}
        self.t={'payload':claims,'signature':self.admin.sign(canonical(claims)).hex()};self.th=digest(canonical(self.t));self.end=claims['expires_at']
        self.hrref=self.h.issue('wf',self.th,'AGENT001',{},self.end);self.h.consume(self.hrref,'wf',self.th,'AGENT001')
        engine=HandoffEngine(self.hr,self.root/'handoffs.db');env=engine.seal('PAYROLL_SERVICE',self.pay.encryption_public_key(),'wf','calculate_bonus',{'employees':['EMP001']})
        self.old=self.p.receive(env,'wf',self.th,'AGENT001',self.end);self.h.fail('wf')
        app=FastAPI();install_recovery(app,self.p,self.admin.public_key(),self.agent.public_key(),self.root/'nonces.db')
        self.client=TestClient(app);self.addCleanup(self.client.close)
    def grant(self):return reconcile_hr(self.root,self.t,self.admin,self.pub)
    def st(self,role):
        with closing(connect(self.root/role/'stages.db','ro')) as c:return state(c,'wf')
    def sql(self,role,sql,args=()):
        with closing(connect(self.root/role/'stages.db','rw')) as c,c:c.execute(sql,args)
    def post(self,g,auth=None,headers=None,query=''):
        path='/stage/payroll/recover-reference';body=canonical({'ticket':self.t,'grant':g})
        if headers is None:headers=(auth or ResourceRequestSigner(self.agent,'PAYROLL_SERVICE')).sign('POST',path,body)
        return self.client.post(path+query,content=body,headers=headers)
    def test_reconcile_and_http_recover(self):
        before=self.st('payroll');hr=self.st('hr');g=self.grant();after=self.st('hr')
        self.assertEqual(after[0][0],'COMPLETED');self.assertEqual(after[0][1:],hr[0][1:]);self.assertEqual(after[1:],hr[1:]);self.assertEqual(self.st('payroll'),before)
        r=self.post(g);self.assertEqual(r.status_code,200);ref=r.json()['reference'];self.assertNotEqual(ref,self.old)
        new=self.st('payroll');self.assertEqual(new[0][1],digest(ref.encode()));self.assertEqual(new[0][2:],before[0][2:]);self.assertEqual(new[1:],before[1:]);self.assertEqual(self.post(g).status_code,403)
        with self.assertRaises(ValueError):self.p.registry.consume(self.old,'wf',self.th,'AGENT001')
        self.assertEqual(self.p.registry.consume(ref,'wf',self.th,'AGENT001'),{'employees':['EMP001']});self.p.registry.complete('wf');self.assertEqual(len(self.st('payroll')[1]),1)
    def test_repeat_reconcile_idempotent(self):
        g=self.grant();before=self.st('hr');again=self.grant();self.assertEqual(g['payload']['reference_hash'],again['payload']['reference_hash']);self.assertEqual(self.st('hr'),before)
    def test_absent_handoff(self):
        self.sql('payroll','DELETE FROM atomic_handoffs');before=self.st('hr')
        with self.assertRaises(ValueError):self.grant()
        self.assertEqual(self.st('hr'),before)
    def test_admitted_successor(self):
        self.p.registry.consume(self.old,'wf',self.th,'AGENT001');before=self.st('hr')
        with self.assertRaises(ValueError):self.grant()
        self.assertEqual(self.st('hr'),before)
    def test_wrong_ticket_scope(self):
        self.sql('payroll','UPDATE stages SET ticket_hash=?',('0'*64,));before=self.st('hr')
        with self.assertRaises(ValueError):self.grant()
        self.assertEqual(self.st('hr'),before)
    def test_missing_sender_admission(self):
        self.sql('hr','DELETE FROM bound_admissions');before=self.st('hr')
        with self.assertRaises(ValueError):self.grant()
        self.assertEqual(self.st('hr'),before)
    def test_downstream_exists(self):
        self.n.registry.issue('wf',self.th,'AGENT001',{},self.end);before=self.st('hr')
        with self.assertRaises(ValueError):self.grant()
        self.assertEqual(self.st('hr'),before)
    def test_expired_successor(self):
        self.sql('payroll','UPDATE stages SET expires_at=?',(time.time()-1,));before=self.st('hr')
        with self.assertRaises(ValueError):self.grant()
        self.assertEqual(self.st('hr'),before)
    def test_invalid_http_proofs(self):
        g=self.grant();before=self.st('payroll')
        self.assertEqual(self.post(g,RequestSigner(self.agent)).status_code,403);self.assertEqual(self.post(g,ResourceRequestSigner(self.agent,'HR_SERVICE')).status_code,403)
        self.assertEqual(self.post(g,ResourceRequestSigner(Ed25519PrivateKey.generate(),'PAYROLL_SERVICE')).status_code,403)
        self.assertEqual(self.post(g,query='?x=1').status_code,400);self.assertEqual(self.st('payroll'),before)
    def test_api_render(self):
        original=(ROOT/'services/stage_api.py').read_text();rendered=render_api(original)
        self.assertIn('receiver.receive(',rendered);self.assertNotIn('protected_data = legacy.receive(',rendered);self.assertEqual(rendered.count('LAB_CONTROLLED_POST_HANDOFF_FAILURE'),1);self.assertNotIn('LAB_CONTROLLED_POST_HANDOFF_FAILURE',render_api(original,fault=False))
        with self.assertRaises(ValueError):render_api(original+'\n')
if __name__=='__main__':unittest.main(verbosity=2)
