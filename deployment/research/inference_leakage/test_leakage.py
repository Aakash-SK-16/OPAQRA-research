import random
import tempfile
import unittest
from pathlib import Path
from run_leakage import check_source,prepare,pair,analyze,fit,score,accuracy,query

def fake(signal):
    rows=[]
    for i in range(12):
        rows.append({str(b):[{'total_ms':10+i/100+signal*b,'body_bytes':323,'metadata':[{'status':200}]} for j in range(3)] for b in (0,1)})
    return rows

class Tests(unittest.TestCase):
    def test_source(self):
        self.assertEqual(len(check_source()),11)
    def test_private_bit_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=[prepare(Path(tmp)/str(v),v) for v in (0,1)]
            self.assertEqual((a.workload,a.case),(b.workload,b.case))
            for role in ('eligibility','calculation','notification'):
                x,y=[query(l.root/role/'facts.db','SELECT * FROM facts ORDER BY id') for l in (a,b)]
                if role=='eligibility':
                    self.assertEqual(x[1:],y[1:]);self.assertEqual(x[0],('R01',1,0));self.assertEqual(y[0],('R01',1,1))
                else:self.assertEqual(x,y)
    def test_constant_control(self):
        r=analyze(fake(0))
        for k in ('1','3'):
            self.assertEqual(r['timing_classifier'][k]['heldout_accuracy'],.5)
            self.assertEqual(r['timing_classifier'][k]['heldout_auc'],.5)
        self.assertEqual(r['exploratory_paired_randomization_p'],1)
    def test_separable_control(self):
        r=analyze(fake(5))
        for k in ('1','3'):
            self.assertEqual(r['timing_classifier'][k]['heldout_accuracy'],1)
            self.assertEqual(r['timing_classifier'][k]['heldout_auc'],1)
        self.assertEqual(r['paired_mean_difference_ms'],5)
    def test_group_split(self):
        r=analyze(fake(5))
        self.assertEqual((r['train_pairs'],r['test_pairs']),(8,4))
        self.assertEqual(r['timing_classifier']['3']['heldout_groups'],8)
        self.assertEqual(r['workflows'],72)
    def test_real_http_pair(self):
        r=pair(random.Random(1))
        self.assertEqual({len(x) for x in r.values()},{3})
        self.assertEqual({o['body_bytes'] for x in r.values() for o in x},{323})
        self.assertTrue(all(len(o['stage_ms'])==4 for x in r.values() for o in x))
        self.assertEqual(r['0'][0]['metadata'],r['1'][0]['metadata'])
if __name__=='__main__':unittest.main(verbosity=2)
