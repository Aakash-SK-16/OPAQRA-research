import unittest
from live_benchmark import validate, stats, verify_state, ROLES

class Tests(unittest.TestCase):
    def setUp(self):
        self.ref = 'opq_stage_' + 'a'*43
        self.data = {'stage':'HR','resource':'HR_SERVICE','reference':self.ref}
    def test_start(self):
        self.assertEqual(validate('HR','HR_SERVICE',self.data,set()),self.ref)
    def test_unknown_field(self):
        with self.assertRaises(ValueError): validate('HR','HR_SERVICE',dict(self.data,salary=85000),set())
    def test_repeat(self):
        with self.assertRaises(ValueError): validate('HR','HR_SERVICE',self.data,{self.ref})
    def test_malformed(self):
        with self.assertRaises(ValueError): validate('HR','HR_SERVICE',dict(self.data,reference='x'),set())
    def test_transition(self):
        with self.assertRaises(ValueError): validate('PAYROLL','PAYROLL_SERVICE',self.data,set())
    def test_completion(self):
        self.assertIsNone(validate('COMPLETED',None,{'stage':'COMPLETED','status':'completed','notifications':'prepared','reference_status':'consumed'},set()))
    def test_stats(self):
        self.assertEqual(stats(list(range(1,21)))['p95_nearest_rank_ms'],19)
        self.assertEqual(stats([1,3])['median_ms'],2)
    def test_duplicate_admission(self):
        s={r:{'stage':'COMPLETED','admissions':1,'outbox_counts':{'PENDING':2} if r=='notification' else {}} for r in ROLES}
        verify_state(s,True)
        s['hr']['admissions']=2
        with self.assertRaises(ValueError): verify_state(s,True)

if __name__=='__main__': unittest.main(verbosity=2)
