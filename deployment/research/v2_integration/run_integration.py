"""Source-only isolated V2 Docker integration; no use of RC1 runtime state."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from importlib.metadata import version

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
ROLES = ('hr', 'payroll', 'notification')
PORTS = dict(zip(ROLES, (8111, 8112, 8113)))
FILES = '''Dockerfile.distributed Dockerfile.stage deployment/isolated-agent/Dockerfile.agent deployment/mcp/Dockerfile
opaqra_core/__init__.py opaqra_core/handoff.py opaqra_core/proof.py opaqra_core/workflow_reference.py opaqra_core/stage_registry.py opaqra_core/stage_bound.py opaqra_core/trace.py opaqra_core/trace_middleware.py opaqra_core/completion_receipt.py
services/distributed_worker.py services/distributed_api.py services/secure_distributed_api.py services/stage_api.py agents/staged_agent.py deployment/isolated-agent/staged_client.py deployment/isolated-agent/check_isolation.py deployment/mcp/controller.py deployment/mcp/mcp_server.py deployment/mcp/test_mcp.py deployment/mcp/test_controller.py'''.split()
PROVISION = '''services/create_database.py services/create_agent_identity.py deployment/provision_flow_keys.py deployment/split_resources.py deployment/authorize_staged_workflow.py'''.split()
EXPECTED = [('EMP001', 'rahul@example.com', 'Dear Rahul Kumar, your approved bonus is INR 8500.00.', 'PENDING'), ('EMP003', 'arjun@example.com', 'Dear Arjun Patel, your approved bonus is INR 9500.00.', 'PENDING')]
ENV = {k:v for k,v in os.environ.items() if not k.startswith('COMPOSE_') and k not in ('DOCKER_HOST','DOCKER_CONTEXT')}


def cmd(args, cwd=ROOT, capture=False, timeout=120):
    return subprocess.run(args, cwd=cwd, env=ENV, check=True, text=True, timeout=timeout,
                          stdout=subprocess.PIPE if capture else None).stdout


def source_check():
    if cmd(['git','branch','--show-current'], capture=True).strip() != 'research/core-hardening':
        raise RuntimeError('Run only in research/core-hardening')
    for f in FILES + PROVISION:
        p = ROOT / f
        if not p.is_file() or p.is_symlink() or p.resolve() != p:
            raise RuntimeError('Missing or unsafe source: ' + f)
    from opaqra_core.proof import StagedRequestSigner, ResourceRequestVerifier
    assert StagedRequestSigner and ResourceRequestVerifier
    if 'ResourceRequestVerifier(' not in (ROOT/'services/stage_api.py').read_text():
        raise RuntimeError('Staged API not migrated')
    for f in ('deployment/isolated-agent/staged_client.py',):
        if 'StagedRequestSigner(' not in (ROOT/f).read_text():
            raise RuntimeError('SDK not migrated')
    return {f: hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in FILES+PROVISION}


def docker_check():
    if os.getuid() == 0 or os.environ.get('DOCKER_HOST') or os.environ.get('DOCKER_CONTEXT'):
        raise RuntimeError('Non-root local Docker context required; unset Docker overrides')
    context = cmd(['docker','context','show'], capture=True).strip()
    info = json.loads(cmd(['docker','context','inspect',context], capture=True))[0]
    if not info['Endpoints']['docker']['Host'].startswith('unix://'):
        raise RuntimeError('Remote Docker context refused')
    cmd(['docker','info','--format','{{.ServerVersion}}'], capture=True)
    cmd(['docker','compose','version'], capture=True)


def copy_source(src, dest):
    for f in FILES:
        dst=dest/f; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(src/f,dst)
    for f in PROVISION:
        dst=dest.parent/f; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(src/f,dst)
    # The context contains only enumerated source, never keys or runtime state.
    shutil.copyfile(Path(__file__).with_name('sdk_probe.py'), dest/'sdk_probe.py')


def render_builds(context, name):
    tags={k:f'{name}-{k}:local' for k in ('distributed','stage','agent','mcp')}
    for path, base, tag in [('Dockerfile.stage','opaqra-distributed:local',tags['distributed']),('deployment/isolated-agent/Dockerfile.agent','opaqra-stage:local',tags['stage']),('deployment/mcp/Dockerfile','opaqra-isolated-agent:local',tags['agent'])]:
        p=context/path; txt=p.read_text(); old='FROM '+base
        if txt.count(old)!=1: raise RuntimeError('Unexpected base image in '+path)
        p.write_text(txt.replace(old,'FROM '+tag,1))
    with (context/'deployment/isolated-agent/Dockerfile.agent').open('a') as f:
        f.write('\nCOPY sdk_probe.py /app/sdk_probe.py\n')
    return tags


def compose_spec(lab, tags):
    common={'user':f'{os.getuid()}:{os.getgid()}','read_only':True,'tmpfs':['/tmp'],'cap_drop':['ALL'],'security_opt':['no-new-privileges:true'],'mem_limit':'256m','pids_limit':64,'restart':'no'}
    def mount(src,dst,ro=True):
        return {'type':'bind','source':str(lab/src),'target':dst,'read_only':ro,'bind':{'create_host_path':False}}
    services={}; networks={}
    for role,port in PORTS.items():
        nets=[role+'-entry', 'agent-'+role]
        if role in ('hr','payroll'): nets+=['hr-payroll']
        if role in ('payroll','notification'): nets+=['payroll-notification']
        services[role]={**common,'image':tags['stage'],'environment':{'OPAQRA_ROLE':role},'command':['python','-m','uvicorn','stage_api:app','--host','0.0.0.0','--port',str(port)],'ports':[f'127.0.0.1::{port}'],'volumes':[mount(f'deployment/flow-data/{role}.db','/resource/private.db'),mount(f'deployment/flow-keys/{role}','/keys/private'),mount('deployment/flow-keys/public','/keys/public'),mount(f'deployment/stage-state/{role}','/state',False)],'networks':nets}
        for net in nets: networks[net]={'internal':not net.endswith('-entry')}
    for role in ('agent','mcp'):
        services[role]={**common,'image':tags[role],'profiles':[role],'mem_limit':'512m','environment':{'HOME':'/tmp','PYTHONDONTWRITEBYTECODE':'1','PYTHONUNBUFFERED':'1'},'volumes':[mount('.opaqra_lab/agent_private.pem','/app/.opaqra_lab/agent_private.pem'),mount('.opaqra_lab/staged_workflow_ticket.json','/app/.opaqra_lab/staged_workflow_ticket.json')],'networks':['agent-'+r for r in ROLES]}
    return {'services':services,'networks':networks}


def ticket(lab):
    cmd([sys.executable,'-B','-m','deployment.authorize_staged_workflow'],lab)
    return json.loads((lab/'.opaqra_lab/staged_workflow_ticket.json').read_text())


def verify_state(lab, t):
    wid=t['payload']['workflow_id']
    for role in ROLES:
        p=lab/f'deployment/stage-state/{role}/stages.db'
        with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)) as db:
            row=db.execute('SELECT status,payload FROM stages WHERE workflow_id=?',(wid,)).fetchone()
            if row != ('COMPLETED','{}'): raise RuntimeError('Incomplete stage: '+role)
            if db.execute('SELECT count(*) FROM bound_admissions WHERE workflow_id=?',(wid,)).fetchone() != (1,): raise RuntimeError('Wrong admission count: '+role)
            rows=db.execute('SELECT employee_id,recipient,message,status FROM outbox WHERE workflow_id=? ORDER BY employee_id',(wid,)).fetchall()
            if rows != (EXPECTED if role=='notification' else []): raise RuntimeError('Incorrect outbox: '+role)


def host_probe(lab, ports, t):
    import requests
    from cryptography.hazmat.primitives import serialization
    from opaqra_core.proof import StagedRequestSigner, ResourceRequestSigner, RequestSigner, canonical
    key=serialization.load_pem_private_key((lab/'.opaqra_lab/agent_private.pem').read_bytes(),password=None)
    signer=StagedRequestSigner(key); v1=RequestSigner(key)
    session=requests.Session(); session.trust_env=False
    checks=[]
    def call(role, endpoint, data, expected, auth=signer, headers=None):
        path='/stage/'+role+'/'+endpoint; body=canonical(data)
        h=headers if headers is not None else auth.sign('POST',path,body)
        with session.post(f'http://127.0.0.1:{ports[role]}{path}',data=body,headers=h,timeout=40,allow_redirects=False) as response:
            if response.status_code!=expected: raise RuntimeError(f'{role}/{endpoint}: expected {expected}, got {response.status_code}')
            checks.append({'endpoint':role+'/'+endpoint,'http':expected})
            return response.json()
    try:
        body={'ticket':t}; path='/stage/hr/start'
        call('hr','start',body,401,headers={'Content-Type':'application/json'})
        call('hr','start',body,401,auth=v1)
        call('hr','start',body,401,auth=ResourceRequestSigner(key,'PAYROLL_SERVICE'))
        h=signer.sign('POST',path,canonical(body)); h['X-Opaqra-Resource']='PAYROLL_SERVICE'
        call('hr','start',body,401,headers=h)
        h=signer.sign('POST',path,canonical(body)); r=call('hr','start',body,200,headers=h)
        if set(r)!={'stage','resource','reference'} or r['stage']!='HR' or r['resource']!='HR_SERVICE': raise RuntimeError('HR response allowlist')
        refs=[r['reference']]; call('hr','start',body,401,headers=h); call('hr','start',body,409)
        for role,next_role in [('hr','payroll'),('payroll','notification'),('notification',None)]:
            data={'ticket':t,'reference':refs[-1]}
            if role=='payroll': call(role,'execute',{'ticket':t,'reference':refs[0]},403)
            if role=='notification': call(role,'receipt',data,403)
            r=call(role,'execute',data,200)
            call(role,'execute',data,403)
            if next_role:
                if set(r)!={'stage','resource','reference','reference_status'} or r['stage']!=next_role.upper() or r['resource']!=next_role.upper()+'_SERVICE' or r['reference_status']!='consumed' or r['reference'] in refs: raise RuntimeError('Transition response mismatch')
                refs.append(r['reference'])
            elif r!={'stage':'COMPLETED','status':'completed','notifications':'prepared','reference_status':'consumed'}: raise RuntimeError('Final response mismatch')
        rec=call('notification','receipt',data,200); again=call('notification','receipt',data,200)
        from opaqra_core.completion_receipt import canonical as rc,digest
        pub=serialization.load_pem_public_key((lab/'deployment/flow-keys/public/notification_signing.pem').read_bytes())
        pub.verify(bytes.fromhex(rec['signature']),rc(rec['payload']))
        expected={'protocol':'OPAQRA-COMPLETION-V1','resource':'NOTIFICATION_SERVICE','workflow_id':t['payload']['workflow_id'],'operation':'prepare_bonus_notifications','status':'completed','notifications':'prepared','reference_status':'consumed','ticket_hash':digest(rc(t)),'reference_hash':digest(refs[-1].encode())}
        if rec!=again or rec['payload']!=expected: raise RuntimeError('Receipt mismatch')
        return checks
    finally: session.close()


def run():
    import requests
    hashes=source_check(); docker_check(); name='opaqra-v2-'+uuid.uuid4().hex[:12]
    parent=Path.home()/'.opaqra-research'/'v2-integration'; parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    lab=parent/name; lab.mkdir(mode=0o700); context=lab/'source'; context.mkdir()
    report={'revision':'28.5.4-v2','project':name,'source_sha256':hashes,'finished':False,'checks':{},'failure':None}
    reportpath=parent/(name+'.json'); cf=lab/'compose.json'; dc=['docker','compose','-p',name,'-f',str(cf)]
    tags={}; started=False; cleaned=False
    try:
        copy_source(ROOT,context); tags=render_builds(context,name)
        # Provision only fresh lab paths; import the verified core from the source-only directory.
        (lab/'datasets').mkdir(); shutil.copytree(context/'opaqra_core',lab/'opaqra_core')
        for f in PROVISION[:-1]: cmd([sys.executable,'-B',f],lab)
        shutil.copyfile(lab/'.opaqra_lab/agent_public.pem',lab/'deployment/flow-keys/public/agent_signing.pem')
        for role in ROLES: (lab/f'deployment/stage-state/{role}').mkdir(parents=True)
        for label,path,ctx in [('distributed','Dockerfile.distributed',context),('stage','Dockerfile.stage',context),('agent','deployment/isolated-agent/Dockerfile.agent',context),('mcp','Dockerfile',context/'deployment/mcp')]:
            args=['docker','build','--tag',tags[label],'-f',str(ctx/path)]
            if label=='agent': args+=['--build-arg','OLLAMA_VERSION='+version('ollama')]
            cmd(args+[str(ctx)],lab,timeout=1800)
        report['image_ids']={k:cmd(['docker','image','inspect','--format','{{.Id}}',v],capture=True).strip() for k,v in tags.items()}
        cf.write_text(json.dumps(compose_spec(lab,tags),indent=2)); cmd(dc+['config','--quiet'],lab)
        started=True; cmd(dc+['up','-d','--no-build','--pull','never',*ROLES],lab)
        ports={}
        for role,p in PORTS.items():
            value=cmd(dc+['port',role,str(p)],lab,capture=True).strip()
            m=re.fullmatch(r'127\.0\.0\.1:(\d+)',value)
            if not m: raise RuntimeError('Unexpected port publication')
            ports[role]=int(m.group(1))
        if len(set(ports.values()))!=3: raise RuntimeError('Port collision')
        with requests.Session() as session:
            session.trust_env=False; deadline=time.monotonic()+60
            for role,port in ports.items():
                while True:
                    try:
                        r=session.get(f'http://127.0.0.1:{port}/',timeout=2,allow_redirects=False)
                        if r.status_code==200 and r.json().get('resource')==role.upper()+'_SERVICE': break
                    except (requests.RequestException,ValueError): pass
                    if time.monotonic()>=deadline: raise RuntimeError('Resource readiness timeout: '+role)
                    time.sleep(1)
        t=ticket(lab); report['checks']['direct_http']=host_probe(lab,ports,t); verify_state(lab,t); print('PASS - Direct V2 workflow and signed receipt; exact state verified',flush=True)
        t=ticket(lab); cmd(dc+['run','--rm','--no-deps','-T','agent','python','/app/sdk_probe.py'],lab,timeout=120); verify_state(lab,t); report['checks']['isolated_sdk']=True; print('PASS - Isolated SDK exact state verified',flush=True)
        t=ticket(lab); cmd(dc+['run','--rm','--no-deps','-T','mcp','python','/app/test_mcp.py','--execute'],lab,timeout=120); verify_state(lab,t); report['checks']['mcp']=True; print('PASS - MCP exact state verified',flush=True)
        for role in ROLES:
            with closing(sqlite3.connect((lab/f'deployment/stage-state/{role}/stages.db').as_uri()+'?mode=ro',uri=True)) as db:
                if db.execute('SELECT status,count(*) FROM stages GROUP BY status').fetchall()!=[('COMPLETED',3)] or db.execute('SELECT count(*) FROM bound_admissions').fetchone()!=(3,): raise RuntimeError('Unexpected aggregate state')
                if db.execute('SELECT count(*) FROM outbox').fetchone()!=((6,) if role=='notification' else (0,)): raise RuntimeError('Unexpected aggregate outbox')
        report['checks']['aggregate']=True; report['finished']=True
    except (Exception,KeyboardInterrupt) as exc:
        report['failure']=type(exc).__name__; print('HALTED:',type(exc).__name__,str(exc) if isinstance(exc,RuntimeError) else 'inspect local lab',file=sys.stderr)
    finally:
        if started:
            try: cmd(dc+['down','--remove-orphans'],lab,timeout=120); cleaned=True
            except Exception: print('Cleanup failed; inspect only project '+name,file=sys.stderr)
        else: cleaned=True
        report['containers_cleaned']=cleaned; report['image_tags']=tags
        with os.fdopen(os.open(reportpath,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'w') as out: json.dump(report,out,indent=2); out.write('\n')
        print('Report:',reportpath)
        print('Private lab retained:',lab)
        print('New image tags retained:',', '.join(tags.values()))
    return 0 if report['finished'] and cleaned else 1


def main():
    p=argparse.ArgumentParser(); g=p.add_mutually_exclusive_group(required=True); g.add_argument('--check',action='store_true'); g.add_argument('--execute',action='store_true'); g.add_argument('--summary',action='store_true'); a=p.parse_args()
    if a.check: source_check(); docker_check(); print('V2 LAB PREFLIGHT PASSED (read-only)'); return 0
    if a.summary:
        for f in sorted((Path.home()/'.opaqra-research/v2-integration').glob('*.json')): print(json.dumps(json.loads(f.read_text()),indent=2))
        return 0
    return run()

if __name__=='__main__': raise SystemExit(main())
