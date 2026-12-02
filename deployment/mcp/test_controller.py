import time
from controller import WorkflowController

class FakeClient:
    def __init__(self): self.calls=0
    def result(self,stage,ref):
        self.calls+=1
        return 200, {'stage':stage,'resource':stage+'_SERVICE','reference':ref,'reference_status':'consumed','salary':85000}
    def start(self): return self.result('HR','opq_stage_A')
    def execute_hr(self,ref): return self.result('PAYROLL','opq_stage_B')
    def execute_payroll(self,ref): return self.result('NOTIFICATION','opq_stage_C')
    def execute_notification(self,ref):
        self.calls+=1
        return 200, {'stage':'COMPLETED','status':'completed','notifications':'prepared','reference_status':'consumed','email':'secret'}

f=FakeClient(); c=WorkflowController(f,time.time()+300)
assert c.run('PAYROLL','x')['error']=='INVALID_TRANSITION' and f.calls==0
r=c.run('START'); assert 'salary' not in r and r['reference']=='opq_stage_A'
assert c.run('HR','wrong')['error']=='INCORRECT_REFERENCE' and f.calls==1
assert c.run('HR',r['reference'])['reference']=='opq_stage_B'
assert c.run('HR',r['reference'])['error']=='INVALID_TRANSITION'
assert c.run('PAYROLL','opq_stage_B')['reference']=='opq_stage_C'
assert 'email' not in c.run('NOTIFICATION','opq_stage_C') and f.calls==4
assert c.run('NOTIFICATION','opq_stage_C')['error']=='INVALID_TRANSITION'
f=FakeClient(); c=WorkflowController(f,time.time()-1)
assert c.run('START')['error']=='AUTHORIZATION_EXPIRED' and f.calls==0
f=FakeClient(); f.start=lambda:(429,{'detail':'secret'}); c=WorkflowController(f,time.time()+300)
assert c.run('START')=={'error':'RESOURCE_REJECTED','http_status':429}
assert c.run('START')['error']=='INVALID_TRANSITION'
print('Controller mock tests passed')
