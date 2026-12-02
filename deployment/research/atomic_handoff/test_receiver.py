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
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey,Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from opaqra_core.handoff import HandoffEngine, ResourceIdentity
from opaqra_core.stage_bound import BoundedStageRegistry, BudgetExceeded
from deployment.research.atomic_handoff.receiver import AtomicReceiver

class CrashReceiver(AtomicReceiver):
    def _checkpoint(self, phase):
        if phase == self.crash_at:
            os._exit(73)

def crash_worker(path, signing, encryption, sender, envelope, expiry, phase):
    identity = ResourceIdentity('PAYROLL_SERVICE')
    identity.signing_key = Ed25519PrivateKey.from_private_bytes(signing)
    identity.encryption_key = X25519PrivateKey.from_private_bytes(encryption)
    receiver = CrashReceiver(path, identity, Ed25519PublicKey.from_public_bytes(sender))
    receiver.crash_at = phase
    receiver.receive(envelope,'wf','ticket','AGENT001',expiry)
    os._exit(74)

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.hr=ResourceIdentity('HR_SERVICE'); self.pay=ResourceIdentity('PAYROLL_SERVICE')
        self.sender=HandoffEngine(self.hr,self.root/'hr.db')
        self.path=self.root/'pay.db'; self.key=self.hr.signing_public_key()
        self.r=AtomicReceiver.create(self.path,self.pay,self.key)
        self.expiry=time.time()+240
    def envelope(self,wf='wf'):
        return self.sender.seal('PAYROLL_SERVICE',self.pay.encryption_public_key(),wf,'calculate_bonus',{'employees':['EMP001']})
    def receive(self,e=None,wf='wf',r=None,expiry=None):
        return (r or self.r).receive(e if e is not None else self.envelope(wf),wf,'ticket','AGENT001',self.expiry if expiry is None else expiry)
    def counts(self):
        with closing(sqlite3.connect(self.path)) as c:
            return tuple(c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('atomic_handoffs','stages','bound_admissions','outbox'))
    def crash(self,phase,e):
        p=mp.get_context('spawn').Process(target=crash_worker,args=(str(self.path),self.pay.signing_key.private_bytes_raw(),self.pay.encryption_key.private_bytes_raw(),self.key.public_bytes_raw(),e,self.expiry,phase))
        p.start();p.join(15)
        if p.is_alive():p.kill();p.join();self.fail('Child timeout')
        self.assertEqual(p.exitcode,73)
    def test_atomic_success_and_actual_consume(self):
        ref=self.receive(); self.assertEqual(self.counts(),(1,1,0,0))
        self.assertEqual(self.r.registry.consume(ref,'wf','ticket','AGENT001'),{'employees':['EMP001']})
        self.r.registry.complete('wf');self.assertEqual(self.counts(),(1,1,1,0))
        with self.assertRaises(ValueError):self.r.registry.consume(ref,'wf','ticket','AGENT001')
        self.assertEqual(self.counts(),(1,1,1,0))
    def test_replay_reopen(self):
        e=self.envelope();self.receive(e);r=AtomicReceiver(self.path,self.pay,self.key)
        with self.assertRaises(ValueError):self.receive(e,r=r)
        self.assertEqual(self.counts(),(1,1,0,0))
    def test_fresh_envelope_same_workflow(self):
        self.receive()
        with self.assertRaises(ValueError):self.receive()
        self.assertEqual(self.counts(),(1,1,0,0))
    def test_invalid_auth(self):
        e=self.envelope();e['signature']='00'*64
        with self.assertRaises(ValueError):self.receive(e)
        with self.assertRaises(ValueError):self.receive(self.envelope('other'))
        self.assertEqual(self.counts(),(0,0,0,0))
    def test_expiry(self):
        with self.assertRaises(ValueError):self.receive(expiry=time.time()-1)
        self.assertEqual(self.counts(),(0,0,0,0))
    def test_stage_insert_failure_rolls_back(self):
        with closing(sqlite3.connect(self.path)) as c,c:
            c.execute("CREATE TRIGGER fail_issue BEFORE INSERT ON stages BEGIN SELECT RAISE(ABORT,'test'); END")
        e=self.envelope()
        with self.assertRaises(ValueError):self.receive(e)
        self.assertEqual(self.counts(),(0,0,0,0))
        with closing(sqlite3.connect(self.path)) as c,c:c.execute('DROP TRIGGER fail_issue')
        self.receive(e);self.assertEqual(self.counts(),(1,1,0,0))
    def test_concurrent_duplicate(self):
        e=self.envelope()
        def attempt(_):
            try:self.receive(e);return True
            except ValueError:return False
        with ThreadPoolExecutor(max_workers=8) as pool:self.assertEqual(sum(pool.map(attempt,range(8))),1)
        self.assertEqual(self.counts(),(1,1,0,0))
    def test_crash_after_replay_insert(self):
        e=self.envelope();self.crash('after_replay_insert',e);self.assertEqual(self.counts(),(0,0,0,0));self.receive(e);self.assertEqual(self.counts(),(1,1,0,0))
    def test_crash_after_stage_insert(self):
        e=self.envelope();self.crash('after_stage_insert',e);self.assertEqual(self.counts(),(0,0,0,0));self.receive(e);self.assertEqual(self.counts(),(1,1,0,0))
    def test_crash_after_commit_response_lost(self):
        e=self.envelope();self.crash('after_commit',e);self.assertEqual(self.counts(),(1,1,0,0))
        with self.assertRaises(ValueError):self.receive(e)
        self.assertEqual(self.counts(),(1,1,0,0))
    def test_no_overwrite_or_legacy_open(self):
        with self.assertRaises(FileExistsError):AtomicReceiver.create(self.path,self.pay,self.key)
        legacy=self.root/'legacy.db';BoundedStageRegistry(legacy,'PAYROLL_SERVICE')
        with self.assertRaises(sqlite3.Error):AtomicReceiver(legacy,self.pay,self.key)
        missing=self.root/'missing.db'
        with self.assertRaises(sqlite3.Error):AtomicReceiver(missing,self.pay,self.key)
        self.assertFalse(missing.exists())
    def test_original_budget_retained(self):
        for n in range(4):
            wf=str(n);ref=self.receive(wf=wf)
            if n<3:self.r.registry.consume(ref,wf,'ticket','AGENT001')
            else:
                with self.assertRaises(BudgetExceeded):self.r.registry.consume(ref,wf,'ticket','AGENT001')
        self.assertEqual(self.counts(),(4,4,3,0))
    def test_notification_recipient(self):
        n=ResourceIdentity('NOTIFICATION_SERVICE');p=HandoffEngine(self.pay,self.root/'p-replay.db')
        r=AtomicReceiver.create(self.root/'notification.db',n,self.pay.signing_public_key())
        e=p.seal(n.resource_id,n.encryption_public_key(),'wf','prepare_notifications',{'bonuses':[]})
        ref=self.receive(e,r=r)
        self.assertEqual(r.registry.consume(ref,'wf','ticket','AGENT001'),{'bonuses':[]})
        r.registry.complete('wf')

if __name__=='__main__':unittest.main(verbosity=2)
