import copy
import unittest
from adversarial import suite

class Signer:
    def sign(self, method,path,body): return {'mock':'proof'}

class Tests(unittest.TestCase):
    def simulate(self, wrong_status=False, mutate=False, invalid_response=False):
        roles=['hr','payroll','notification']
        state={r:{'stage':None,'admissions':0,'outbox_counts':{}} for r in roles}
        codes=[401,401,403,401,200,401,409,401,401,403,403,200,403,403,200,403,403,200,403]
        report={'cases':[]}; i=0
        def send(route,body,headers,parse):
            nonlocal i
            n=i; i+=1; code=codes[n]; data=None
            if n==0 and mutate: state['hr']['stage']='READY'
            if n==0 and wrong_status: code=200
            if n==4:
                state['hr']['stage']='READY'
                data={'stage':'HR','resource':'HR_SERVICE','reference':'opq_stage_'+'B'*43}
                if invalid_response: data['salary']=100
            elif n==11:
                state['hr'].update(stage='COMPLETED',admissions=1); state['payroll']['stage']='READY'
                data={'stage':'PAYROLL','resource':'PAYROLL_SERVICE','reference':'opq_stage_'+'C'*43,'reference_status':'consumed'}
            elif n==14:
                state['payroll'].update(stage='COMPLETED',admissions=1); state['notification']['stage']='READY'
                data={'stage':'NOTIFICATION','resource':'NOTIFICATION_SERVICE','reference':'opq_stage_'+'D'*43,'reference_status':'consumed'}
            elif n==17:
                state['notification'].update(stage='COMPLETED',admissions=1,outbox_counts={'PENDING':2})
                data={'stage':'COMPLETED','status':'completed','notifications':'prepared','reference_status':'consumed'}
            return code,data
        suite({'payload':{'department':'Engineering'}},Signer(),Signer(),send,lambda:copy.deepcopy(state),report)
        return report,i
    def test_full_sequence(self):
        report,n=self.simulate(); self.assertEqual(n,19); self.assertEqual(sum(x['kind']=='negative' for x in report['cases']),15); self.assertTrue(all(x['passed'] for x in report['cases'])); self.assertEqual(report['unique_references'],3)
    def test_unexpected_status(self):
        with self.assertRaises(RuntimeError): self.simulate(wrong_status=True)
    def test_side_effect_rejected(self):
        with self.assertRaises(RuntimeError): self.simulate(mutate=True)
    def test_response_allowlist(self):
        with self.assertRaises(ValueError): self.simulate(invalid_response=True)
if __name__=='__main__': unittest.main(verbosity=2)
