"""Synthetic lost-HR-response experiment. Offline operator recovery, no automatic retry."""
import argparse, json, subprocess, sys, time, uuid
from pathlib import Path
import requests
from cryptography.hazmat.primitives import serialization
from recover_handoff import rotate, read_state, canonical, digest, require_stopped
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from opaqra_core.proof import StagedRequestSigner
from sdk.staged_client import StagedWorkflowClient
COMPOSE=['docker','compose','-p','opaqra-stage','-f','compose.stage.yml','-f','compose.agent-isolation.yml','-f','compose.mcp.yml']
ROLES=['hr','payroll','notification']
STATE=ROOT/'deployment/stage-state'


def compose(*args): subprocess.run(COMPOSE+list(args),cwd=ROOT,check=True)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--execute',action='store_true',required=True); p.parse_args()
    if not __debug__: raise RuntimeError('Run without Python optimization')
    lab=ROOT/'.opaqra_lab'; keys=ROOT/'deployment/flow-keys'
    ticket=json.loads((lab/'staged_workflow_ticket.json').read_text()); claims=ticket['payload']; wid=claims['workflow_id']
    assert claims['expires_at']-time.time()>150,'Generate fresh authorization'
    admin=serialization.load_pem_private_key((keys/'admin/signing.pem').read_bytes(),password=None)
    public=serialization.load_pem_public_key((keys/'public/admin_signing.pem').read_bytes())
    public.verify(bytes.fromhex(ticket['signature']),canonical(claims))
    # Ensure admin private key matches before creating any resource effects.
    public.verify(admin.sign(b'OPAQRA recovery key check'),b'OPAQRA recovery key check')
    agent_pub=(keys/'public/agent_signing.pem').read_bytes()
    agent=serialization.load_pem_private_key((lab/'agent_private.pem').read_bytes(),password=None)
    signer=StagedRequestSigner(agent)
    def state(role): return read_state(STATE,role,wid)
    with requests.Session() as s:
        s.trust_env=False
        b=s.get('http://127.0.0.1:8200/api/bound',timeout=10); b.raise_for_status(); resources=b.json()['resources']
        assert {x['resource'] for x in resources}==set(ROLES) and all(x['available'] and x['remaining']>=1 for x in resources),'Insufficient budget'
        assert all(state(role)==(None,0,[]) for role in ROLES),'Use a fresh workflow'
        client=StagedWorkflowClient(ticket)
        status,result=client.start(); assert status==200 and result['stage']=='HR'; hr_ref=result['reference']
        path='/stage/hr/execute'; body=canonical({'ticket':ticket,'reference':hr_ref})
        def hr_post(stream=False): return s.post('http://127.0.0.1:8111'+path,data=body,headers=signer.sign('POST',path,body),timeout=40,allow_redirects=False,stream=stream)
        with hr_post(stream=True) as r:
            assert r.status_code==200,'HR response not successful'
            # Never read response body containing the successor reference.
        hr_before=state('hr'); pay_before=state('payroll')
        assert hr_before[0][0]=='COMPLETED' and hr_before[1]==1
        assert pay_before[0][0]=='READY' and pay_before[1]==0 and not pay_before[2]
        assert state('notification')==(None,0,[])
        print('PASS - HR committed; successor response body discarded',flush=True)
        try:
            compose('stop',*ROLES); require_stopped()
            bundle=lab/('handoff-recovery-'+wid+'-'+uuid.uuid4().hex+'.json')
            ref=rotate(STATE,ticket,hr_ref,admin,public,agent_pub,bundle)
            stored=json.loads(bundle.read_text()); receipt=stored['receipt']; public.verify(bytes.fromhex(receipt['signature']),canonical(receipt['payload']))
            pay_after=state('payroll')
            assert pay_after[0][2]==digest(ref.encode()) and pay_before[0][2]!=pay_after[0][2]
            assert pay_before[0][:2]==pay_after[0][:2] and pay_before[0][3:]==pay_after[0][3:] and pay_before[1:]==pay_after[1:]
            assert state('hr')==hr_before and state('notification')==(None,0,[])
            print('PASS - Signed recovery; old successor hash replaced; no new admission',flush=True)
        finally:
            compose('up','-d','--no-build','--no-deps',*ROLES)
        deadline=time.monotonic()+20
        for port in (8111,8112,8113):
            while True:
                try:
                    with s.get('http://127.0.0.1:%d/'%port,timeout=2) as r:
                        if r.status_code==200: break
                except requests.RequestException: pass
                if time.monotonic()>=deadline: raise RuntimeError('Resource unavailable after restart')
                time.sleep(.25)
        with hr_post() as r: assert r.status_code==403,'Consumed HR reference not rejected'
        assert state('hr')==hr_before
        print('PASS - Original HR execution replay rejected',flush=True)
        status,result=client.execute_payroll(ref)
        assert status==200 and result['stage']=='NOTIFICATION' and result['reference_status']=='consumed' and result['resource']=='NOTIFICATION_SERVICE'
        successor=result['reference']; assert isinstance(successor,str) and successor.startswith('opq_stage_') and successor not in (ref,hr_ref)
        status,result=client.execute_notification(successor)
        assert status==200 and result['stage']=='COMPLETED' and result['status']=='completed' and result['notifications']=='prepared' and result['reference_status']=='consumed'
        assert state('hr')==hr_before
        assert all(state(role)[0][0]=='COMPLETED' and state(role)[1]==1 for role in ROLES)
        assert state('notification')[2]==[('PENDING',2)]
        print('PASS - Payroll and Notification completed under original ticket and workflow',flush=True)
        print('PASS - Exactly one admission per resource; two pending notifications',flush=True)
        print('LIVE HANDOFF RECOVERY PASSED; notifications prepared only')

if __name__=='__main__':
    try: main()
    except Exception as exc:
        print('TEST HALTED:',type(exc).__name__,'- reconcile before retrying',file=sys.stderr)
        if isinstance(exc,AssertionError): print(str(exc),file=sys.stderr)
        sys.exit(1)
