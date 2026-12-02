import unittest
import model

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.results=model.run_models()
    def test_invariants(self):
        self.assertFalse(self.results['normal']['violations'])
        self.assertEqual(len(model.state_invariants(model.State()))+len(model.edge_invariants(model.State(),'none',model.State())),14)
    def test_negative_controls(self):
        for mutation, invariant in model.MUTATIONS.items():
            with self.subTest(mutation=mutation):self.assertIn(invariant,self.results['negative_controls'][mutation]['violations'])
    def test_witnesses(self):
        self.assertEqual(set(self.results['normal']['witnesses']),set(model.WITNESSES))
        self.assertIn('sender 0 becomes uncertain',self.results['normal']['witnesses']['recovered_workflow_receipt'])
    def test_repeated_loss(self):
        trace=self.results['normal']['witnesses']['twice_rotated_after_lost_rotation_receipt']
        self.assertEqual(trace.count('commit reference rotation'),2)
        self.assertIn('lose response generation bit 2',trace)
        self.assertGreaterEqual(trace.count('reconcile HR and sign current-generation grant'),2)
    def test_abort_preserves_state(self):
        s=model.State(stages=(model.PROCESSING,model.ABSENT,model.ABSENT),admissions=(1,0,0),known=1)
        self.assertEqual(dict(model.steps(s))['receiver 1 aborts before commit'],s)
        s=model.State(stages=(model.COMPLETED,model.READY,model.ABSENT),admissions=(1,0,0),handoffs=(True,False),grant=0)
        self.assertEqual(dict(model.steps(s))['rotation aborts before commit'],s)
    def test_stale_grant_and_reference(self):
        s=model.State(stages=(model.COMPLETED,model.READY,model.ABSENT),admissions=(1,0,0),handoffs=(True,False),grant=0,generation=1,known=3)
        self.assertNotIn('commit reference rotation',dict(model.steps(s)))
        self.assertNotIn('admit stage 1',dict(model.steps(s)))
    def test_no_successor_no_reconcile(self):
        s=model.State(stages=(model.UNCONFIRMED,model.ABSENT,model.ABSENT),admissions=(1,0,0),stopped=True)
        self.assertNotIn('reconcile HR and sign current-generation grant',dict(model.steps(s)))
    def test_no_generalized_reconciliation(self):
        s=model.State(stages=(model.COMPLETED,model.UNCONFIRMED,model.READY),admissions=(1,1,0),handoffs=(True,True),stopped=True)
        self.assertNotIn('reconcile HR and sign current-generation grant',dict(model.steps(s)))
if __name__=='__main__':unittest.main(verbosity=2)
