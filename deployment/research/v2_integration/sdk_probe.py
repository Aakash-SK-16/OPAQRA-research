"""Run inside the disposable non-root agent; no model inference."""
import json
import os
from pathlib import Path
from sdk.staged_client import StagedWorkflowClient

assert os.getuid()!=0
status=dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
assert int(status['CapEff'].strip(),16)==0 and status['NoNewPrivs'].strip()=='1'
assert os.statvfs('/').f_flag & os.ST_RDONLY
for path in ('/resource/private.db','/keys/private/signing.pem','/app/datasets/enterprise.db','/app/deployment/flow-keys/admin/signing.pem','/var/run/docker.sock'):
    assert not Path(path).exists()
lab=Path('/app/.opaqra_lab')
assert set(os.listdir(lab))=={'agent_private.pem','staged_workflow_ticket.json'}
assert all(os.statvfs(p).f_flag & os.ST_RDONLY for p in lab.iterdir())
client=StagedWorkflowClient(json.loads((lab/'staged_workflow_ticket.json').read_text()))
refs=[]
for stage,next_stage in [('start','HR'),('hr','PAYROLL'),('payroll','NOTIFICATION'),('notification','COMPLETED')]:
    code,result=client.request(stage,refs[-1] if refs else None)
    assert code==200 and result['stage']==next_stage
    if next_stage!='COMPLETED':
        expected={'stage','resource','reference'} | ({'reference_status'} if stage!='start' else set())
        assert set(result)==expected and result['resource']==next_stage+'_SERVICE'
        assert result['reference'] not in refs; refs.append(result['reference'])
    else: assert result=={'stage':'COMPLETED','status':'completed','notifications':'prepared','reference_status':'consumed'}
print('PASS - Isolated V2 SDK; three unique references; restricted response shape')
