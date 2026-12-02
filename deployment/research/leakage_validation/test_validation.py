import random
import unittest
from run_validation import bootstrap,holm,timing,classify,validate_pairs,source_check,base

def fixture(delta=0):
    return [{str(b):[{'stage_ms':[10,10+b*delta,10,10],'total_ms':40+b*delta,'body_bytes':323,'metadata':[{'status':200,'body_bytes':n} for n in (81,81,81,80)]} for _ in range(3)] for b in (0,1)} for _ in range(6)]

class Tests(unittest.TestCase):
    def test_source(self):self.assertEqual(len(source_check()),11)
    def test_constant(self):
        r=timing(fixture());self.assertEqual(r['timing']['total']['paired_bootstrap_mean_ci95_ms'],[0,0]);self.assertEqual(r['timing']['total']['randomization_p'],1)
    def test_stage_signal(self):
        r=timing(fixture(5));self.assertEqual(r['timing']['eligibility']['mean_difference_ms'],5);self.assertEqual(r['timing']['total']['paired_bootstrap_mean_ci95_ms'],[5,5]);self.assertEqual(r['timing']['notification']['mean_difference_ms'],0)
    def test_holm(self):self.assertEqual(holm({'a':.01,'b':.03,'c':.04,'d':.9}),{'a':.04,'b':.09,'c':.09,'d':.9})
    def test_fixed_classifier(self):
        r=classify(fixture(5),3,42,1);self.assertEqual(r['accuracy'],1);self.assertEqual(r['auc_pair_bootstrap_ci95'],[1,1])
        r=classify(fixture(),1,42,1);self.assertEqual(r['accuracy'],.5);self.assertEqual(r['auc'],.5)
    def test_incomplete(self):
        p=fixture();p[0]['1'].pop()
        with self.assertRaises(ValueError):validate_pairs(p)
    def test_bad_timing(self):
        p=fixture();p[0]['0'][0]['total_ms']=float('nan')
        with self.assertRaises(ValueError):validate_pairs(p)
    def test_real_http(self):
        p=base.pair(random.Random(288202));self.assertEqual({len(v) for v in p.values()},{3});self.assertEqual({r['body_bytes'] for v in p.values() for r in v},{323});self.assertTrue(all(len(r['stage_ms'])==4 for v in p.values() for r in v))
if __name__=='__main__':unittest.main(verbosity=2)
