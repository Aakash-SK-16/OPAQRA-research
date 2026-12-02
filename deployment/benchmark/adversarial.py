"""Regression benchmark for the local synthetic OPAQRA deployment only."""
import argparse
import copy
import json
import os
import sys
import time
import uuid
from pathlib import Path
from live_benchmark import ROOT, ROLES, canonical, snapshot, validate, verify_state

START = (8111, '/stage/hr/start')
HR = (8111, '/stage/hr/execute')
PAYROLL = (8112, '/stage/payroll/execute')
NOTIFICATION = (8113, '/stage/notification/execute')
RECEIPT = (8113, '/stage/notification/receipt')


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def suite(ticket, signer, wrong_signer, send, state, report):
    """Transport and state reader are injected for offline regression tests."""
    seen = set()
    def payload(ref=None, auth=None):
        result = {'ticket': ticket if auth is None else auth}
        if ref is not None:
            result['reference'] = ref
        return canonical(result)

    def call(name, route, body, expected, headers=None, negative=True):
        before = state() if negative else None
        t = time.perf_counter()
        status, data = send(route, body, headers, expected == 200)
        row = {'case': name, 'kind': 'negative' if negative else 'positive',
               'expected_http': expected, 'actual_http': status,
               'latency_ms': round((time.perf_counter()-t)*1000, 3), 'passed': False}
        report['cases'].append(row)
        if negative:
            row['workflow_state_unchanged'] = state() == before
            check(row['workflow_state_unchanged'], name + ': unexpected workflow state change')
        check(status == expected, name + ': unexpected HTTP status')
        row['passed'] = True
        print('PASS - %s | HTTP %d' % (name, status), flush=True)
        return data

    def signed(name, route, body, status, key=None):
        return call(name, route, body, status,
                    (key or signer).sign('POST', route[1], body), status != 200)

    start_body = payload()
    call('unsigned initialization', START, start_body, 401)
    signed('unregistered signing key', START, start_body, 401, wrong_signer)
    forged = copy.deepcopy(ticket)
    forged['payload']['department'] = 'Finance'
    signed('modified signed authorization', START, payload(auth=forged), 403)
    call('proof bound to wrong endpoint', START, start_body, 401,
         signer.sign('POST', HR[1], start_body))
    headers = signer.sign('POST', START[1], start_body)
    hr_ref = validate('HR', 'HR_SERVICE', call('authorized initialization', START, start_body, 200, headers, False), seen)
    call('exact signed request replay', START, start_body, 401, headers)
    signed('duplicate initialization with fresh proof', START, start_body, 409)
    hr_body = payload(hr_ref)
    call('stolen reference and ticket without proof', HR, hr_body, 401)
    signed('stolen reference with wrong key', HR, hr_body, 401, wrong_signer)
    signed('unknown reference', HR, payload('opq_stage_'+'A'*43), 403)
    signed('HR reference at Payroll endpoint', PAYROLL, hr_body, 403)
    pay_ref = validate('PAYROLL', 'PAYROLL_SERVICE', signed('authorized HR execution', HR, hr_body, 200), seen)
    signed('consumed HR reference', HR, hr_body, 403)
    signed('wrong reference for initialized Payroll', PAYROLL, hr_body, 403)
    pay_body = payload(pay_ref)
    notify_ref = validate('NOTIFICATION', 'NOTIFICATION_SERVICE', signed('authorized Payroll execution', PAYROLL, pay_body, 200), seen)
    signed('consumed Payroll reference', PAYROLL, pay_body, 403)
    notify_body = payload(notify_ref)
    signed('receipt before Notification completion', RECEIPT, notify_body, 403)
    validate('COMPLETED', None, signed('authorized Notification execution', NOTIFICATION, notify_body, 200), seen)
    signed('consumed Notification reference', NOTIFICATION, notify_body, 403)
    verify_state(state(), True)
    check(len(seen) == 3, 'Unexpected reference count')
    report['unique_references'] = len(seen)
    report['final_state'] = state()


def main():
    import requests
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    sys.path.insert(0, str(ROOT))
    from opaqra_core.proof import StagedRequestSigner
    ticket = json.loads((ROOT/'.opaqra_lab/staged_workflow_ticket.json').read_text())
    claims = ticket['payload']
    pub = ROOT/'deployment/flow-keys/public'
    admin = serialization.load_pem_public_key((pub/'admin_signing.pem').read_bytes())
    admin.verify(bytes.fromhex(ticket['signature']), canonical(claims))
    policy = {'protocol':'OPAQRA-STAGED-V1','principal':'AGENT001','department':'Engineering','operation':'prepare_bonus_notifications','bonus_percent':10}
    check(all(claims.get(k)==v for k,v in policy.items()) and claims['expires_at']-time.time()>=180, 'Fresh fixed-policy ticket required')
    key = serialization.load_pem_private_key((ROOT/'.opaqra_lab/agent_private.pem').read_bytes(),password=None)
    agent_pub = serialization.load_pem_public_key((pub/'agent_signing.pem').read_bytes())
    agent_pub.verify(key.sign(b'OPAQRA benchmark identity check'),b'OPAQRA benchmark identity check')
    signer = StagedRequestSigner(key)
    wrong = StagedRequestSigner(Ed25519PrivateKey.generate())
    wid = claims['workflow_id']
    def state(): return snapshot(ROOT,wid)
    verify_state(state(),False)
    report = {'schema':'OPAQRA-ADVERSARIAL-V1','run_id':uuid.uuid4().hex,'started_at_epoch':time.time(), 'proof_protocol':'OPAQRA-POP-V2','outcome':'INCOMPLETE','cases':[]}
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.get('http://127.0.0.1:8200/api/bound',timeout=10,allow_redirects=False) as r:
                r.raise_for_status(); resources=r.json()['resources']
            check(len(resources)==3 and {x['resource'] for x in resources}==set(ROLES) and all(x['available'] and x['remaining']>=1 for x in resources),'Insufficient available capacity')
            for port in (8111,8112,8113):
                with session.get('http://127.0.0.1:%d/'%port,timeout=5,allow_redirects=False) as r:
                    check(r.status_code==200,'Resource unavailable')
            def send(route,body,headers,parse):
                with session.post('http://127.0.0.1:%d%s'%route,data=body,headers=headers if headers is not None else {'Content-Type':'application/json'},timeout=40,allow_redirects=False) as r:
                    return r.status_code, r.json() if parse and r.status_code==200 else None
            suite(ticket,signer,wrong,send,state,report)
        report['outcome']='COMPLETED'
    except Exception as exc:
        report['error_type']=type(exc).__name__
        raise
    finally:
        cases=report['cases']
        report['summary']={kind:{'attempted':sum(x['kind']==kind for x in cases),'passed':sum(x['kind']==kind and x['passed'] for x in cases)} for kind in ('negative','positive')}
        folder=ROOT/'deployment/benchmark/adversarial-results'; folder.mkdir(parents=True,exist_ok=True)
        path=folder/(report['run_id']+'.json')
        with os.fdopen(os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:
            json.dump(report,f,indent=2,allow_nan=False); f.write('\n')
        print('Report:',path.relative_to(ROOT)); print(json.dumps(report['summary'],indent=2))
    print('ADVERSARIAL BENCHMARK PASSED; notifications prepared only')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true',required=True)
    parser.parse_args()
    try: main()
    except Exception as exc:
        print('BENCHMARK HALTED:',type(exc).__name__,'- reconcile before any retry',file=sys.stderr)
        sys.exit(1)
