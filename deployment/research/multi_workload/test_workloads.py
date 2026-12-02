import copy
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from deployment.research.multi_workload.run_workloads import Lab, PATHS, check_source, query, trial
from deployment.research.multi_workload.workloads import WORKLOADS, CASES
from opaqra_core.handoff import canonical
from cryptography.exceptions import InvalidSignature

class Tests(unittest.TestCase):
    def lab(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        return Lab(Path(tmp.name),'health_coverage','mixed')
    def test_source(self): self.assertEqual(len(check_source()),5)
    def test_all_cases(self):
        for name in WORKLOADS:
            for case in CASES:
                with self.subTest(name=name,case=case):
                    r=trial(name,case);self.assertTrue(r['exact']);self.assertTrue(r['restricted_responses']);self.assertEqual(r['response_bytes'],323)
                    if case=='none':self.assertEqual(r['notifications'],0)
    def test_policy_boundaries(self):
        self.assertEqual(WORKLOADS['procurement'].calculate(100000),100000)
        self.assertEqual(WORKLOADS['procurement'].calculate(100001),0)
        self.assertEqual(WORKLOADS['health_coverage'].calculate(62500),50000)
        self.assertEqual(WORKLOADS['expense_reimbursement'].calculate(20001),20000)
        self.assertEqual(WORKLOADS['hr_bonus'].calculate(19),1)
    def test_separate_schema(self):
        l=self.lab()
        self.assertEqual([[r[1] for r in query(p,'PRAGMA table_info(facts)')] for p in l.facts],[['id','plan_active','service_covered'],['id','claim_minor'],['id','name','recipient']])
    def test_wrong_workload_signed_ticket(self):
        l=self.lab();t=copy.deepcopy(l.ticket);t['payload']['workload']='procurement';t['signature']=l.admin.sign(canonical(t['payload'])).hex()
        with self.assertRaises(ValueError):l.request(0,PATHS[0],ticket=t)
        self.assertEqual(query(l.db[0],'SELECT * FROM stages'),[])
    def test_tampered_ticket(self):
        l=self.lab();t=copy.deepcopy(l.ticket);t['payload']['workload']='procurement'
        with self.assertRaises(InvalidSignature):l.request(0,PATHS[0],ticket=t)
        self.assertEqual(query(l.db[0],'SELECT * FROM stages'),[])
    def test_wrong_resource_and_replay(self):
        l=self.lab();b=canonical({'ticket':l.ticket});h=l.sign[1].sign('POST',PATHS[0],b)
        with self.assertRaises(ValueError):l.call(0,PATHS[0],b,h)
        h=l.sign[0].sign('POST',PATHS[0],b);l.call(0,PATHS[0],b,h)
        with self.assertRaises(ValueError):l.call(0,PATHS[0],b,h)
        self.assertEqual(query(l.db[0],'SELECT count(*) FROM stages'),[(1,)])
    def test_consumed_and_wrong_reference(self):
        l=self.lab();r=l.request(0,PATHS[0])['reference'];p=l.request(0,PATHS[1],r)['reference']
        with self.assertRaises(ValueError):l.request(0,PATHS[1],r)
        with self.assertRaises(ValueError):l.request(1,PATHS[2],r)
        self.assertEqual(query(l.db[1],'SELECT count(*) FROM bound_admissions'),[(0,)])
        l.request(1,PATHS[2],p);self.assertEqual(query(l.db[1],'SELECT count(*) FROM bound_admissions'),[(1,)])
    def test_exact_output_negative_control(self):
        l=self.lab();l.execute()
        with closing(sqlite3.connect(l.db[2])) as c,c:c.execute("UPDATE outbox SET message='incorrect'")
        with self.assertRaisesRegex(ValueError,'Exact outbox mismatch'):l.check_state()
    def test_response_negative_control(self):
        l=self.lab();l.execute();l.responses[-1]['unexpected']='value'
        with self.assertRaisesRegex(ValueError,'Final response shape'):l.check_state()
if __name__=='__main__':unittest.main(verbosity=2)
