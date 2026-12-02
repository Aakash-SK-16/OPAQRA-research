import copy
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from opaqra_core.key import CapabilityIssuer, CapabilityVerifier, serialize
from admission import CapabilityAdmission

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name)/'admissions.db'
        self.issuer = CapabilityIssuer()
        self.scope = dict(authenticated_agent='AGENT001', employee_id='EMP001',
                          operation_id='synthetic-operation', function='check_bonus_eligibility')
        self.store = CapabilityAdmission.provision(self.db, self.issuer.public_key(), 'HR_SERVICE')
        self.cap = self.issue()

    def issue(self, **changes):
        args = dict(agent_id='AGENT001', resource='HR_SERVICE', employee_id='EMP001',
                    operation_id='synthetic-operation', allowed_function='check_bonus_eligibility')
        args.update(changes)
        return self.issuer.issue(**args)

    def allow(self, cap=None, **changes):
        return self.store.admit(self.cap if cap is None else cap, **(self.scope | changes))['authorized']

    def count(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute('SELECT count(*) FROM admissions').fetchone()[0]

    def test_signature_verification_is_repeatable(self):
        v = CapabilityVerifier(self.issuer.public_key())
        scope = dict(agent_id='AGENT001', resource='HR_SERVICE', employee_id='EMP001',
                     operation_id='synthetic-operation', function='check_bonus_eligibility')
        self.assertTrue(v.verify(self.cap, **scope)['authorized'])
        self.assertTrue(v.verify(self.cap, **scope)['authorized'])
        self.assertEqual(self.count(), 0)

    def test_admission_and_replay(self):
        self.assertTrue(self.allow()); self.assertFalse(self.allow()); self.assertEqual(self.count(), 1)

    def test_reopen(self):
        self.assertTrue(self.allow())
        self.store = CapabilityAdmission(self.db, self.issuer.public_key(), 'HR_SERVICE')
        self.assertFalse(self.allow()); self.assertEqual(self.count(), 1)

    def test_concurrent(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(lambda _: self.allow(), range(8)))
        self.assertEqual(sum(outcomes), 1); self.assertEqual(self.count(), 1)

    def test_scope(self):
        for k in self.scope:
            self.assertFalse(self.allow(**{k:'wrong'}))
        self.assertFalse(self.allow(self.issue(resource='PAYROLL_SERVICE')))
        self.assertEqual(self.count(), 0); self.assertTrue(self.allow())

    def test_tamper_and_forgery(self):
        cap = copy.deepcopy(self.cap); cap['payload']['employee_id']='EMP002'
        self.assertFalse(self.allow(cap, employee_id='EMP002'))
        other = CapabilityIssuer()
        forged = other.issue('AGENT001','HR_SERVICE','EMP001','synthetic-operation','check_bonus_eligibility')
        self.assertFalse(self.allow(forged)); self.assertEqual(self.count(), 0)

    def test_expiry_and_future(self):
        for delta in (400,-400):
            with patch('opaqra_core.key.time.time', return_value=self.cap['payload']['issued_at']+delta):
                self.assertFalse(self.allow())
        self.assertEqual(self.count(), 0)

    def test_expiry_after_verification(self):
        with patch('admission.time.time', side_effect=[self.cap['payload']['issued_at'],self.cap['payload']['expires_at']]):
            self.assertFalse(self.allow())
        self.assertEqual(self.count(),0)

    def test_malformed_signed_claims(self):
        for field,value in [('capability_id','not-uuid'),('issued_at',True),('expires_at',float('nan')),('expires_at',self.cap['payload']['issued_at']+301)]:
            cap=copy.deepcopy(self.cap); cap['payload'][field]=value
            cap['signature']=self.issuer._private_key.sign(serialize(cap['payload'])).hex()
            self.assertFalse(self.allow(cap))
        self.assertEqual(self.count(), 0)

    def test_same_id_resigned(self):
        self.assertTrue(self.allow())
        cap = copy.deepcopy(self.cap); cap['payload']['employee_id']='EMP002'
        cap['signature']=self.issuer._private_key.sign(serialize(cap['payload'])).hex()
        self.assertFalse(self.allow(cap, employee_id='EMP002')); self.assertEqual(self.count(),1)

    def test_new_capability_same_scope(self):
        self.assertTrue(self.allow()); self.assertTrue(self.allow(self.issue())); self.assertEqual(self.count(),2)

    def test_no_reset(self):
        self.assertTrue(self.allow())
        with self.assertRaises(FileExistsError):
            CapabilityAdmission.provision(self.db,self.issuer.public_key(),'HR_SERVICE')
        self.assertFalse(self.allow()); self.assertEqual(self.count(),1)
        self.db.unlink()
        self.assertFalse(self.allow()); self.assertFalse(self.db.exists())
        with self.assertRaises(sqlite3.Error):
            CapabilityAdmission(self.db,self.issuer.public_key(),'HR_SERVICE')

    def test_identity_mismatch(self):
        with self.assertRaises(ValueError):
            CapabilityAdmission(self.db,self.issuer.public_key(),'PAYROLL_SERVICE')
        with self.assertRaises(ValueError):
            CapabilityAdmission(self.db,CapabilityIssuer().public_key(),'HR_SERVICE')

    def test_rollback_on_failure(self):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON admissions BEGIN SELECT RAISE(ABORT,'test'); END")
        self.assertFalse(self.allow()); self.assertEqual(self.count(),0)
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute('DROP TRIGGER fail_insert')
        self.assertTrue(self.allow())

if __name__=='__main__': unittest.main(verbosity=2)
