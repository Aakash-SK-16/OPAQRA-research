import copy
import multiprocessing as mp
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from opaqra_core.handoff import HandoffEngine,ResourceIdentity,canonical
from opaqra_core.proof import ResourceRequestSigner,RequestSigner
from deployment.research.atomic_handoff.receiver import AtomicReceiver
from deployment.research.reference_delivery.recovery import ReferenceRecovery,PROTOCOL,digest


def signed(key, payload):
    return {'payload':payload,'signature':key.sign(canonical(payload)).hex()}

class CrashRecovery(ReferenceRecovery):
    def _checkpoint(self,phase):
        if phase == self.crash_at:
            os._exit(73)


def crash_worker(root, resource, sender_key, admin_key, agent_key, body, headers, phase):
    # Receiver constructor verifies provisioned resource; rotation does not decrypt handoffs.
    identity=ResourceIdentity(resource)
    receiver=AtomicReceiver(Path(root)/'stage.db',identity,Ed25519PublicKey.from_public_bytes(sender_key))
    r=CrashRecovery(receiver,Ed25519PublicKey.from_public_bytes(admin_key),Ed25519PublicKey.from_public_bytes(agent_key),Path(root)/'nonces.db')
    r.crash_at=phase
    r.recover(body,headers)
    os._exit(74)

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.hr=ResourceIdentity('HR_SERVICE'); self.pay=ResourceIdentity('PAYROLL_SERVICE')
        self.admin=Ed25519PrivateKey.generate(); self.agent=Ed25519PrivateKey.generate()
        self.receiver=AtomicReceiver.create(self.root/'stage.db',self.pay,self.hr.signing_public_key())
        self.recovery=self.reopen()
        now=time.time()
        self.ticket=signed(self.admin,{'protocol':'OPAQRA-STAGED-V1','principal':'AGENT001','department':'Engineering','operation':'prepare_bonus_notifications','bonus_percent':10,'agent_key_fingerprint':self.recovery.fingerprint,'workflow_id':'wf','issued_at':now,'expires_at':now+300})
        self.th=digest(canonical(self.ticket))
        self.sender=HandoffEngine(self.hr,self.root/'hr.db')
        self.env=self.sender.seal(self.pay.resource_id,self.pay.encryption_public_key(),'wf','calculate_bonus',{'employees':['EMP001']})
        self.old=self.receiver.receive(self.env,'wf',self.th,'AGENT001',self.ticket['payload']['expires_at'])
    def reopen(self):
        return ReferenceRecovery(self.receiver,self.admin.public_key(),self.agent.public_key(),self.root/'nonces.db')
    def row(self):
        with closing(sqlite3.connect(self.receiver.path)) as c:
            return c.execute('SELECT * FROM stages WHERE workflow_id=?',('wf',)).fetchone()
    def counts(self):
        with closing(sqlite3.connect(self.receiver.path)) as c:
            return tuple(c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('atomic_handoffs','stages','bound_admissions','outbox'))
    def grant(self, **changes):
        now=time.time()
        payload={'protocol':PROTOCOL,'workflow_id':'wf','ticket_hash':self.th,'principal':'AGENT001','resource':self.pay.resource_id,'predecessor':'HR_SERVICE','predecessor_status':'COMPLETED','reference_hash':self.row()[1],'issued_at':now,'expires_at':now+60}
        payload.update(changes)
        return signed(self.admin,payload)
    def request(self,grant=None,ticket=None,signer=None):
        body=canonical({'ticket':self.ticket if ticket is None else ticket,'grant':self.grant() if grant is None else grant})
        return body,(signer or ResourceRequestSigner(self.agent,self.pay.resource_id)).sign('POST',self.recovery.path,body)
    def recover(self,grant=None):return self.recovery.recover(*self.request(grant))
    def consume(self,ref):return self.receiver.registry.consume(ref,'wf',self.th,'AGENT001')
    def assert_unchanged(self,row):self.assertEqual(self.row(),row);self.assertEqual(self.counts(),(1,1,0,0))
    def test_rotation_preserves_state_and_old_ref_invalid(self):
        before=self.row(); ref=self.recover();after=self.row()
        self.assertNotEqual(ref,self.old);self.assertEqual(after[1],digest(ref.encode()));self.assertEqual(before[:1]+before[2:],after[:1]+after[2:]);self.assertEqual(self.counts(),(1,1,0,0))
        with self.assertRaises(ValueError):self.consume(self.old)
        self.assertEqual(self.consume(ref),{'employees':['EMP001']});self.receiver.registry.complete('wf');self.assertEqual(self.counts(),(1,1,1,0))
        with self.assertRaises(ValueError):self.consume(ref)
    def test_grant_one_rotation_fresh_proof(self):
        grant=self.grant(); self.recover(grant);row=self.row()
        with self.assertRaises(ValueError):self.reopen().recover(*self.request(grant))
        self.assert_unchanged(row)
    def test_exact_proof_replay(self):
        request=self.request(); self.recovery.recover(*request); row=self.row()
        with self.assertRaises(ValueError):self.reopen().recover(*request)
        self.assert_unchanged(row)
    def test_repeated_loss_new_grant(self):
        first=self.recover(); second=self.recover();self.assertNotEqual(first,second)
        with self.assertRaises(ValueError):self.consume(first)
        self.consume(second);self.assertEqual(self.counts(),(1,1,1,0))
    def test_wrong_scope(self):
        row=self.row()
        for changes in ({'workflow_id':'other'},{'resource':'NOTIFICATION_SERVICE'},{'principal':'OTHER'},{'ticket_hash':'0'*64},{'reference_hash':'0'*64},{'predecessor':'PAYROLL_SERVICE'},{'predecessor_status':'UNCONFIRMED'}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.recover(self.grant(**changes))
        self.assert_unchanged(row)
    def test_invalid_grant_or_ticket(self):
        row=self.row(); grant=self.grant();grant['signature']='00'*64
        with self.assertRaises(ValueError):self.recover(grant)
        ticket=copy.deepcopy(self.ticket);ticket['signature']='00'*64
        with self.assertRaises(ValueError):self.recovery.recover(*self.request(ticket=ticket))
        self.assert_unchanged(row)
    def test_wrong_key_resource_or_protocol(self):
        row=self.row()
        for signer in (ResourceRequestSigner(Ed25519PrivateKey.generate(),self.pay.resource_id), ResourceRequestSigner(self.agent,'NOTIFICATION_SERVICE'), RequestSigner(self.agent)):
            with self.assertRaises(ValueError):self.recovery.recover(*self.request(signer=signer))
        self.assert_unchanged(row)
    def test_expired_grant_and_stage(self):
        now=time.time();row=self.row()
        with self.assertRaises(ValueError):self.recover(self.grant(issued_at=now-20,expires_at=now-1))
        self.assert_unchanged(row)
        with closing(sqlite3.connect(self.receiver.path)) as c,c:c.execute('UPDATE stages SET expires_at=?',(now-1,))
        row=self.row()
        with self.assertRaises(ValueError):self.recover()
        self.assert_unchanged(row)
    def test_expired_ticket(self):
        self.ticket['payload']['issued_at']=time.time()-301; self.ticket['payload']['expires_at']=time.time()-1;self.ticket=signed(self.admin,self.ticket['payload']);self.th=digest(canonical(self.ticket))
        with closing(sqlite3.connect(self.receiver.path)) as c,c:c.execute('UPDATE stages SET ticket_hash=?',(self.th,))
        row=self.row()
        with self.assertRaises(ValueError):self.recover()
        self.assert_unchanged(row)
    def test_admitted_states_not_rotated(self):
        self.consume(self.old)
        for status in ('PROCESSING','UNCONFIRMED','COMPLETED'):
            with closing(sqlite3.connect(self.receiver.path)) as c,c:c.execute('UPDATE stages SET status=?',(status,))
            row=self.row()
            with self.assertRaises(ValueError):self.recover()
            self.assertEqual(self.row(),row)
        self.assertEqual(self.counts(),(1,1,1,0))
    def test_concurrent_same_grant(self):
        grant=self.grant()
        def attempt(_):
            try:return self.recover(grant)
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=8) as pool:refs=[r for r in pool.map(attempt,range(8)) if r]
        self.assertEqual(len(refs),1);self.assertEqual(self.counts(),(1,1,0,0));self.consume(refs[0])
    def test_concurrent_consume_vs_rotation(self):
        grant=self.grant()
        def rotate():
            try:return self.recover(grant)
            except ValueError:return None
        def consume():
            try:self.consume(self.old);return True
            except ValueError:return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(rotate); b=pool.submit(consume);ref=a.result();consumed=b.result()
        self.assertNotEqual(bool(ref),consumed)
        if ref:self.consume(ref)
        self.assertEqual(self.counts(),(1,1,1,0))
    def crash(self,phase,grant):
        body,headers=self.request(grant)
        p=mp.get_context('spawn').Process(target=crash_worker,args=(str(self.root),self.pay.resource_id,self.hr.signing_public_key().public_bytes_raw(),self.admin.public_key().public_bytes_raw(),self.agent.public_key().public_bytes_raw(),body,headers,phase))
        p.start();p.join(15)
        if p.is_alive():p.kill();p.join();self.fail('child timeout')
        self.assertEqual(p.exitcode,73)
    def test_crash_before_commit(self):
        grant=self.grant();row=self.row();self.crash('before_commit',grant);self.assert_unchanged(row)
        ref=self.recover(grant);self.consume(ref)
    def test_crash_after_commit(self):
        grant=self.grant();row=self.row();self.crash('after_commit',grant)
        self.assertNotEqual(self.row()[1],row[1]);self.assertEqual(self.counts(),(1,1,0,0))
        with self.assertRaises(ValueError):self.recover(grant)
        ref=self.recover();self.consume(ref)
    def test_no_atomic_handoff_record(self):
        with closing(sqlite3.connect(self.receiver.path)) as c,c:c.execute('DELETE FROM atomic_handoffs')
        row=self.row()
        with self.assertRaises(ValueError):self.recover()
        self.assertEqual(self.row(),row)

if __name__=='__main__':unittest.main(verbosity=2)
