"""Real loopback HTTP with three separate Python service processes; no Docker required."""
import json, os, select, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from deployment.research.distributed_workloads.run_distributed import Lab, ROLE_NAMES, WORKLOADS, CASES, sources, spec, ready
from deployment.research.multi_workload.run_workloads import PATHS, query

class Tests(unittest.TestCase):
    def test_source(self): self.assertEqual(len(sources()),11)
    def test_compose_scope(self):
        with tempfile.TemporaryDirectory() as d:
            lab=Lab(Path(d)/'lab','hr_bonus','mixed'); c=spec(lab,'unique:local'); self.assertEqual(set(c['services']),set(ROLE_NAMES))
            for r,s in c['services'].items():
                self.assertTrue(s['read_only']);self.assertEqual(s['ports'],['127.0.0.1::8080']);self.assertEqual(s['image'],'unique:local');self.assertEqual(len(s['volumes']),3)
                self.assertTrue(all(Path(m['source']).is_relative_to(lab.root/r) for m in s['volumes']));self.assertEqual([m['read_only'] for m in s['volumes']],[True,True,False])
            self.assertFalse(set(c['services']['eligibility']['networks']) & set(c['services']['notification']['networks']))
    def group(self,name,case,n=1,quota=False):
        with tempfile.TemporaryDirectory() as d:
            lab=Lab(Path(d)/'lab',name,case); procs=[];lab.urls=['']*3
            try:
                for i in reversed(range(3)):
                    cmd=[sys.executable,'-B','-m','deployment.research.distributed_workloads.service']+lab.service_args(i)
                    if i<2:cmd+=['--peer',lab.urls[i+1]]
                    p=subprocess.Popen(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True);procs.append(p)
                    self.assertTrue(select.select([p.stdout],[],[],10)[0],'startup timeout');port=int(p.stdout.readline());lab.urls[i]=f'http://127.0.0.1:{port}'
                ready(lab)
                for i in range(n):lab.execute(negative=i==0)
                if quota:
                    t=lab.ticket();r=lab.call(0,PATHS[0],{'ticket':t});lab.call(0,PATHS[1],{'ticket':t,'reference':r['reference']},429)
                    # This probe intentionally leaves a fourth READY stage. Verify budget and no downstream changes.
                    db=lab.root/'eligibility'/'state'/'stages.db';self.assertEqual(query(db,'SELECT status FROM stages WHERE workflow_id=?',(t['payload']['workflow_id'],)),[('READY',)]);self.assertEqual(query(db,'SELECT count(*) FROM bound_admissions'),[(3,)])
                self.assertEqual(len(lab.observations),n);self.assertEqual(len(lab.probes),9)
                self.assertTrue(all(o['response_bytes']==323 for o in lab.observations))
            finally:
                for p in procs:
                    p.terminate()
                    try:p.wait(timeout=5)
                    except subprocess.TimeoutExpired:p.kill();p.wait()
                    p.stdout.close()
            if not quota:lab.verify()
    def test_hr(self):
        for case in CASES:
            with self.subTest(case=case):self.group('hr_bonus',case)
    def test_health(self):
        for case in CASES:
            with self.subTest(case=case):self.group('health_coverage',case)
    def test_finance(self):
        for case in CASES:
            with self.subTest(case=case):self.group('expense_reimbursement',case)
    def test_procurement(self):
        for case in CASES:
            with self.subTest(case=case):self.group('procurement',case)
    def test_shared_state_three_workflows(self):self.group('hr_bonus','mixed',3)
    def test_quota(self):self.group('hr_bonus','mixed',3,True)
if __name__=='__main__':unittest.main(verbosity=2)
