import sys, tempfile, time, unittest
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from deployment.research.recovery_comparison.run_comparison import Lab,trial,CASES,verify_sources
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

class Tests(unittest.TestCase):
    def labs(self):
        for v in ('retrieval','rotation'):
            with tempfile.TemporaryDirectory() as tmp:
                yield v,Lab(Path(tmp),v)
    def test_sources(self):self.assertEqual(len(verify_sources()),6)
    def test_cases(self):
        for c in CASES:
            for v in ('retrieval','rotation'):
                with self.subTest(c=c,v=v):self.assertTrue(trial(v,c)['exact_payload'])
    def test_wrong_key_scope_and_expiry(self):
        for v,l in self.labs():
            l.issue(); before=l.row();now=time.time()
            for change in ({'resource':'NOTIFICATION_SERVICE'},{'reference_hash':'0'*64},{'issued_at':now-20,'expires_at':now-1}):
                with self.assertRaises(ValueError):l.recover(l.grant(**change))
            with self.assertRaises(ValueError):l.recovery.recover(*l.request(l.grant(),Ed25519PrivateKey.generate()))
            self.assertEqual(before,l.row())
            with closing(l.receiver._connect()) as c,c:c.execute('UPDATE stages SET expires_at=?',(time.time()-1,))
            with self.assertRaises(ValueError):l.recover()
            self.assertEqual(l.counts(),[1,1,0,0])
    def test_exact_proof_replay(self):
        for v,l in self.labs():
            l.issue(); req=l.request(l.grant());l.recovery.recover(*req);l.reopen()
            with self.assertRaises(ValueError):l.recovery.recover(*req)
    def test_old_grant_fresh_proof(self):
        for v,l in self.labs():
            old=l.issue();g=l.grant();l.recover(g)
            if v=='rotation':
                with self.assertRaises(ValueError):l.recover(g)
            else:self.assertEqual(l.recover(g),old)
    def test_atomic_retention_rollback(self):
        for v,l in self.labs():
            def fail(phase):
                if phase=='after_stage_insert':raise RuntimeError('test rollback')
            l.receiver._checkpoint=fail
            with self.assertRaises(RuntimeError):l.issue()
            self.assertEqual(l.counts(),[0,0,0,0])
            if v=='retrieval':
                with closing(l.receiver._connect()) as c:self.assertEqual(c.execute('SELECT count(*) FROM retained_reference').fetchone()[0],0)
            l.receiver._checkpoint=lambda phase:None;l.issue();self.assertEqual(l.counts(),[1,1,0,0])
    def test_ciphertext_tamper(self):
        for v,l in self.labs():
            if v!='retrieval':continue
            l.issue();before=l.row()
            with closing(l.receiver._connect()) as c,c:c.execute('UPDATE retained_reference SET ciphertext=zeroblob(length(ciphertext))')
            with self.assertRaises(ValueError):l.recover()
            self.assertEqual(before,l.row())
    def test_rotation_rollback(self):
        for v,l in self.labs():
            l.issue();before=l.row();g=l.grant()
            def fail(phase):
                if phase=='before_commit':raise RuntimeError('test rollback')
            l.recovery._checkpoint=fail
            with self.assertRaises(RuntimeError):l.recover(g)
            self.assertEqual(before,l.row());l.reopen();l.recover(g)
if __name__=='__main__':unittest.main(verbosity=2)
