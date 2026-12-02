"""Explicitly approved synthetic workflow; discard final body and kill/restart Notification AFTER commit."""
import argparse, json, sqlite3, subprocess, sys, time
from contextlib import closing
from pathlib import Path
import requests
from cryptography.hazmat.primitives import serialization
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from opaqra_core.completion_receipt import canonical, digest
from opaqra_core.proof import StagedRequestSigner
from sdk.staged_client import StagedWorkflowClient
COMPOSE = ['docker','compose','-p','opaqra-stage','-f','compose.stage.yml','-f','compose.agent-isolation.yml','-f','compose.mcp.yml']
RECEIPT = '/stage/notification/receipt'
EXECUTE = '/stage/notification/execute'
BASE = 'http://127.0.0.1:8113'

def snapshot(wid):
    path=ROOT/'deployment/stage-state/notification/stages.db'
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('BEGIN')
        row=c.execute('SELECT status FROM stages WHERE workflow_id=?',(wid,)).fetchone()
        admission=c.execute('SELECT COUNT(*) FROM bound_admissions WHERE workflow_id=?',(wid,)).fetchone()[0]
        outbox=c.execute('SELECT status, COUNT(*) FROM outbox WHERE workflow_id=? GROUP BY status ORDER BY status',(wid,)).fetchall()
        return {'stage':row[0] if row else None,'admissions':admission,'outbox':outbox}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--execute',action='store_true',required=True); p.parse_args()
    ticket=json.loads((ROOT/'.opaqra_lab/staged_workflow_ticket.json').read_text()); claims=ticket['payload']; wid=claims['workflow_id']
    assert claims['expires_at']-time.time()>90, 'Generate a fresh ticket first'
    key=serialization.load_pem_private_key((ROOT/'.opaqra_lab/agent_private.pem').read_bytes(),password=None)
    signer=StagedRequestSigner(key)
    public=serialization.load_pem_public_key((ROOT/'deployment/flow-keys/public/notification_signing.pem').read_bytes())
    with requests.Session() as session:
        session.trust_env=False
        def post(path, payload, signed=True, stream=False):
            body=canonical(payload)
            headers=signer.sign('POST',path,body) if signed else {'Content-Type':'application/json'}
            return session.post(BASE+path,data=body,headers=headers,timeout=40,allow_redirects=False,stream=stream)
        with post(RECEIPT,{},signed=False) as r: assert r.status_code==401, 'Receipt route not enforcing proof'
        print('PASS - Unsigned receipt rejected',flush=True)
        budget=session.get('http://127.0.0.1:8200/api/bound',timeout=10); budget.raise_for_status()
        resources=budget.json()['resources']; assert len(resources)==3 and all(x['available'] and x['remaining']>=1 for x in resources), 'Insufficient budget'
        assert snapshot(wid)=={'stage':None,'admissions':0,'outbox':[]}, 'Use a new workflow'
        client=StagedWorkflowClient(ticket)
        status,result=client.start(); assert status==200 and result['stage']=='HR'; ref=result['reference']
        for method, stage in [(client.execute_hr,'PAYROLL'),(client.execute_payroll,'NOTIFICATION')]:
            status,result=method(ref); assert status==200 and result['stage']==stage and result['reference_status']=='consumed'; ref=result['reference']
        body={'ticket':ticket,'reference':ref}
        with post(RECEIPT,body) as r: assert r.status_code==403, 'Premature receipt issued'
        print('PASS - Receipt unavailable before completion',flush=True)
        with post(EXECUTE,body,stream=True) as r:
            assert r.status_code==200, 'Final operation not confirmed'
            # Do not read the response body. This simulates loss of the application acknowledgement body, not loss of HTTP headers.
        before=snapshot(wid)
        assert before=={'stage':'COMPLETED','admissions':1,'outbox':[('PENDING',2)]}, 'Unexpected commit evidence'
        print('PASS - Completion committed; response body discarded',flush=True)
        try:
            subprocess.run(COMPOSE+['kill','-s','SIGKILL','notification'],cwd=ROOT,check=True)
        finally:
            subprocess.run(COMPOSE+['up','-d','--no-build','--no-deps','notification'],cwd=ROOT,check=True)
        deadline=time.monotonic()+20
        while True:
            try:
                with session.get(BASE+'/',timeout=2) as r:
                    if r.status_code==200: break
            except requests.RequestException: pass
            if time.monotonic()>=deadline: raise RuntimeError('Notification unavailable after restart')
            time.sleep(.5)
        print('PASS - Notification killed after commit and restarted',flush=True)
        expected={'protocol':'OPAQRA-COMPLETION-V1','resource':'NOTIFICATION_SERVICE','workflow_id':wid,'operation':'prepare_bonus_notifications','status':'completed','notifications':'prepared','reference_status':'consumed','ticket_hash':digest(canonical(ticket)),'reference_hash':digest(ref.encode())}
        def read_receipt():
            with post(RECEIPT,body) as r:
                assert r.status_code==200, 'Receipt unavailable'; data=r.json()
            assert set(data)=={'payload','signature'} and data['payload']==expected
            public.verify(bytes.fromhex(data['signature']),canonical(data['payload']))
            return data
        first=read_receipt(); assert read_receipt()==first
        print('PASS - Resource signature verified; repeated receipt identical',flush=True)
        with post(RECEIPT,{'ticket':ticket,'reference':'opq_stage_wrong'}) as r: assert r.status_code==403
        print('PASS - Wrong reference rejected',flush=True)
        with post(EXECUTE,body) as r: assert r.status_code==403
        print('PASS - Execution replay rejected',flush=True)
        assert snapshot(wid)==before
        print('PASS - Admissions and outbox unchanged after receipt retrieval and replay',flush=True)
        print('LIVE RECEIPT TEST PASSED; notifications prepared only')

if __name__=='__main__':
    try: main()
    except Exception as exc:
        print('TEST HALTED:',type(exc).__name__,'- reconcile before any retry',file=sys.stderr)
        if isinstance(exc,AssertionError): print(str(exc),file=sys.stderr)
        sys.exit(1)
