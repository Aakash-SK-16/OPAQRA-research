"""Compare deterministic tool transcripts. Synthetic baseline adapters; live OPAQRA optional."""
import argparse
import json
import os
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Synthetic Engineering fixture only. No production database is read by baselines.
FIXTURE = (
    {'employee_id':'EMP001','name':'Rahul Kumar','department':'Engineering','salary':85000,'email':'rahul@example.com'},
    {'employee_id':'EMP003','name':'Arjun Patel','department':'Engineering','salary':95000,'email':'arjun@example.com'},
    {'employee_id':'EMP005','name':'Karthik Raj','department':'Engineering','salary':78000,'email':'karthik@example.com'},
)
SENSITIVE = {'employee_id','name','email','salary','bonus_paise','message','recipient'}

def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()

def profile(transcript):
    counts = {}
    def walk(x):
        if isinstance(x,dict):
            for k,v in x.items():
                if k in SENSITIVE: counts[k] = counts.get(k,0)+1
                walk(v)
        elif isinstance(x,list):
            for v in x: walk(v)
    for response in transcript: walk(response)
    return {'tool_responses':len(transcript),'canonical_response_bytes':sum(len(canonical(x)) for x in transcript),
            'sensitive_field_types':sorted(counts),'sensitive_field_occurrences':sum(counts.values()),
            'occurrences_by_type':counts}

def prepare(row):
    return {'employee_id':row['employee_id'],'recipient':row['email'], 'bonus_paise':row['salary']*10}

def baselines():
    # A: deterministic orchestrator gets records, filters and computes bonuses itself.
    exposed = [dict(x) for x in FIXTURE]
    eligible = [r for r in exposed if r['salary']>80000]
    bonuses = [prepare(r) for r in eligible]
    a = [{'stage':'HR'}, {'stage':'PAYROLL','records':exposed},
         {'stage':'NOTIFICATION','bonuses':bonuses}, {'stage':'COMPLETED','notifications':'prepared'}]
    # B: fixed, task-scoped coordinator keeps records/bonus results private.
    # This is a least-privilege interface simulation, not an auth/isolation benchmark.
    internal = [r for r in FIXTURE if r['salary']>80000]
    outbox = [prepare(r) for r in internal]
    b = [{'stage':'HR'}, {'stage':'PAYROLL'}, {'stage':'NOTIFICATION'},
         {'stage':'COMPLETED','notifications':'prepared'}]
    assert outbox == bonuses and len(outbox)==2
    return {'raw_record_baseline':dict(profile(a),pending_notifications=len(bonuses)),
            'least_privilege_baseline':dict(profile(b),pending_notifications=len(outbox))}

def live():
    import sys
    import requests
    from cryptography.hazmat.primitives import serialization
    from live_benchmark import ROUTES, ROLES, ROOT as BENCH_ROOT, validate, snapshot, verify_state
    sys.path.insert(0,str(ROOT))
    from opaqra_core.proof import StagedRequestSigner
    # Validate precisely the same fixed authorization used by the deployed benchmark.
    ticket=json.loads((ROOT/'.opaqra_lab/staged_workflow_ticket.json').read_text())
    claims=ticket['payload']; wid=claims['workflow_id']
    pub=serialization.load_pem_public_key((ROOT/'deployment/flow-keys/public/admin_signing.pem').read_bytes())
    pub.verify(bytes.fromhex(ticket['signature']),canonical(claims))
    expected={'protocol':'OPAQRA-STAGED-V1','principal':'AGENT001','department':'Engineering','operation':'prepare_bonus_notifications','bonus_percent':10}
    if any(claims.get(k)!=v for k,v in expected.items()) or claims['expires_at']-time.time()<180:
        raise ValueError('Fresh fixed-policy authorization required')
    key=serialization.load_pem_private_key((ROOT/'.opaqra_lab/agent_private.pem').read_bytes(),password=None)
    signer=StagedRequestSigner(key)
    verify_state(snapshot(BENCH_ROOT,wid),False)
    seen=set(); ref=None; transcript=[]; body_bytes=0
    with requests.Session() as session:
        session.trust_env=False
        response=session.get('http://127.0.0.1:8200/api/bound',timeout=10,allow_redirects=False)
        response.raise_for_status(); resources=response.json()['resources']
        if len(resources)!=3 or {r['resource'] for r in resources}!=set(ROLES) or not all(r['available'] and r['remaining']>=1 for r in resources):
            raise ValueError('Insufficient capacity')
        for port in (8111,8112,8113):
            if session.get('http://127.0.0.1:%s/'%port,timeout=5,allow_redirects=False).status_code!=200:
                raise ValueError('Resource unavailable')
        for name,port,path,stage,resource in ROUTES:
            payload={'ticket':ticket}
            if ref is not None: payload['reference']=ref
            body=canonical(payload)
            response=session.post('http://127.0.0.1:%s%s'%(port,path),data=body,headers=signer.sign('POST',path,body),timeout=40,allow_redirects=False)
            if response.status_code!=200: raise ValueError('Unexpected HTTP status')
            data=response.json(); ref=validate(stage,resource,data,seen)
            transcript.append(data); body_bytes+=len(response.content)
            print(name.upper()+': validated response',flush=True)
    verify_state(snapshot(BENCH_ROOT,wid),True)
    if len(seen)!=3: raise ValueError('Wrong reference count')
    return dict(profile(transcript),wire_response_bytes=body_bytes,unique_references=len(seen),pending_notifications=2,allowlist_passes=len(transcript))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--execute',action='store_true',help='Run one live synthetic workflow; otherwise baseline adapters only')
    args=p.parse_args()
    report={'schema':'OPAQRA-CONFIDENTIALITY-V1','run_id':uuid.uuid4().hex,'outcome':'BASELINES_ONLY', 'architectures':baselines(),
            'limitations':['Baseline adapters are local deterministic interface simulations, not deployed systems.', 'No actual model is invoked; measured surface is tool responses only.', 'Field-name counts are not formal information leakage or a guarantee against encoded secrets, timing, metadata or inference.', 'Output equivalence checked between baseline adapters; live run validates two pending notifications, not exact message or amount equivalence.', 'Canonical JSON bytes exclude headers, requests, system prompts and transport framing. No cross-architecture latency claim.']}
    failed=False
    if args.execute:
        try:
            report['architectures']['opaqra_live']=live(); report['outcome']='COMPLETED'
        except Exception as e:
            report['outcome']='INCOMPLETE'; report['error_type']=type(e).__name__; failed=True
    out=ROOT/'deployment/benchmark/confidentiality-results'; out.mkdir(parents=True,exist_ok=True)
    path=out/(report['run_id']+'.json')
    fd=os.open(str(path),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as f: json.dump(report,f,indent=2,allow_nan=False); f.write('\n')
    print(json.dumps(report,indent=2)); print('Report:',path.relative_to(ROOT))
    if failed: raise SystemExit('HALTED: reconcile before any retry; no automatic retries')

if __name__=='__main__': main()
