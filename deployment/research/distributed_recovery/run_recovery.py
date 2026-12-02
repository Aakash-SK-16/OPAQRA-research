"""Disposable Docker experiment: HR post-handoff failure, quiesced reconciliation,
reference recovery over real V2 HTTP, and exact completion. No original runtime access."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from deployment.research.v2_integration import run_integration as base
from deployment.research.distributed_recovery.adapter import render_api, receiver_for
from deployment.research.distributed_recovery.reconcile import reconcile_hr, state, connect
from deployment.research.reference_delivery.recovery import digest
from opaqra_core.handoff import canonical
from opaqra_core.proof import StagedRequestSigner, ResourceRequestSigner, RequestSigner
from cryptography.hazmat.primitives import serialization
import requests

EXTRA=['deployment/research/atomic_handoff/receiver.py','deployment/research/reference_delivery/recovery.py','deployment/research/distributed_recovery/adapter.py']
HERE=Path(__file__).resolve().parent
PARENT=Path.home()/'.opaqra-research'/'distributed-recovery'

def preflight():
    hashes=base.source_check()
    for f in EXTRA+['deployment/research/distributed_recovery/reconcile.py','deployment/research/distributed_recovery/run_recovery.py']:
        p=ROOT/f
        if not p.is_file() or p.resolve()!=p or p.is_symlink(): raise RuntimeError('Unsafe or missing source: '+f)
        hashes[f]=digest(p.read_bytes())
    render_api((ROOT/'services/stage_api.py').read_text())
    base.docker_check()
    return hashes

def copy_lab(lab,name):
    context=lab/'source'; context.mkdir()
    base.copy_source(ROOT,context)
    tags=base.render_builds(context,name)
    for f in EXTRA:
        dst=context/f;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/f,dst)
    api=context/'services/stage_api.py';api.write_text(render_api(api.read_text()))
    with (context/'Dockerfile.stage').open('a') as f:f.write('\nCOPY deployment/research/ /app/deployment/research/\n')
    return context,tags

def provision(lab,context):
    (lab/'datasets').mkdir();shutil.copytree(context/'opaqra_core',lab/'opaqra_core')
    for f in base.PROVISION[:-1]:base.cmd([sys.executable,'-B',f],lab)
    keys=lab/'deployment/flow-keys';shutil.copyfile(lab/'.opaqra_lab/agent_public.pem',keys/'public/agent_signing.pem')
    for role in base.ROLES:
        target=lab/f'deployment/stage-state/{role}';target.mkdir(parents=True)
        if role!='hr':receiver_for(role,target,keys/role,keys/'public',create=True)

def ports_ready(dc,lab):
    ports={}
    for role,p in base.PORTS.items():
        value=base.cmd(dc+['port',role,str(p)],lab,capture=True).strip()
        m=re.fullmatch(r'127\.0\.0\.1:(\d+)',value)
        if not m:raise RuntimeError('Unexpected port binding')
        ports[role]=int(m.group(1))
    if len(set(ports.values()))!=3:raise RuntimeError('Port collision')
    with requests.Session() as session:
        session.trust_env=False;deadline=time.monotonic()+30
        for role,port in ports.items():
            while True:
                try:
                    r=session.get(f'http://127.0.0.1:{port}/',timeout=2,allow_redirects=False)
                    if r.status_code==200 and r.json().get('resource')==role.upper()+'_SERVICE':break
                except (requests.RequestException,ValueError):pass
                if time.monotonic()>=deadline:raise RuntimeError('Service readiness failure: '+role)
                time.sleep(.5)
    return ports

def quiesce(dc,lab,name):
    base.cmd(dc+['stop',*base.ROLES],lab,timeout=60)
    if base.cmd(['docker','ps','--filter','label=com.docker.compose.project='+name,'--format','{{.ID}}'],lab,capture=True).strip():raise RuntimeError('Lab still has running containers')

def read_stage(lab,role,wid):
    with closing(connect(lab/f'deployment/stage-state/{role}/stages.db','ro')) as db:
        db.execute('BEGIN');return state(db,wid)

def run():
    hashes=preflight();name='opaqra-recovery-'+uuid.uuid4().hex[:12]
    PARENT.mkdir(parents=True,exist_ok=True,mode=0o700);lab=PARENT/name;lab.mkdir(mode=0o700)
    report={'revision':'28.6.4-distributed-recovery','project':name,'source_sha256':hashes,'finished':False,'checks':{},'http':[],'failure':None}
    cf=lab/'compose.json';dc=['docker','compose','-p',name,'-f',str(cf)];tags={};started=False;cleaned=False
    try:
        ctx,tags=copy_lab(lab,name);report['rendered_api_sha256']=digest((ctx/'services/stage_api.py').read_bytes())
        tags={k:tags[k] for k in ('distributed','stage')}
        provision(lab,ctx)
        for label,f in [('distributed','Dockerfile.distributed'),('stage','Dockerfile.stage')]:
            base.cmd(['docker','build','--tag',tags[label],'-f',str(ctx/f),str(ctx)],lab,timeout=1800)
        report['image_ids']={k:base.cmd(['docker','image','inspect','--format','{{.Id}}',v],capture=True).strip() for k,v in tags.items()}
        spec=base.compose_spec(lab,{**tags,'agent':name+'-unused-agent:local','mcp':name+'-unused-mcp:local'})
        for role in ('agent','mcp'):del spec['services'][role]
        cf.write_text(json.dumps(spec,indent=2));base.cmd(dc+['config','--quiet'],lab)
        started=True;base.cmd(dc+['up','-d','--no-build','--pull','never',*base.ROLES],lab)
        ports=ports_ready(dc,lab);t=base.ticket(lab);wid=t['payload']['workflow_id']
        key=serialization.load_pem_private_key((lab/'.opaqra_lab/agent_private.pem').read_bytes(),None);signer=StagedRequestSigner(key)
        session=requests.Session();session.trust_env=False
        def call(role,ep,data,status,auth=signer,headers=None):
            path='/stage/'+role+'/'+ep;body=canonical(data);h=headers if headers is not None else auth.sign('POST',path,body)
            with session.post(f'http://127.0.0.1:{ports[role]}{path}',data=body,headers=h,timeout=20,allow_redirects=False) as r:
                report['http'].append({'endpoint':role+'/'+ep,'expected':status,'actual':r.status_code})
                if r.status_code!=status:raise RuntimeError('Unexpected HTTP status: '+role+'/'+ep)
                return r.json()
        try:
            hr=call('hr','start',{'ticket':t},200)['reference']
            call('hr','execute',{'ticket':t,'reference':hr},502)
            call('hr','execute',{'ticket':t,'reference':hr},403)
            quiesce(dc,lab,name);report['checks']['quiescence_verified']=True
            a=read_stage(lab,'hr',wid);b=read_stage(lab,'payroll',wid)
            if a[0][0]!='UNCONFIRMED' or len(a[1])!=1 or b[0][0]!='READY' or b[1] or b[2]:raise RuntimeError('Controlled failure state mismatch')
            report['checks']['sender_uncertain_successor_committed']=True
            admin=serialization.load_pem_private_key((lab/'deployment/flow-keys/admin/signing.pem').read_bytes(),None)
            grant=reconcile_hr(lab/'deployment/stage-state',t,admin,(lab/'.opaqra_lab/agent_public.pem').read_bytes())
            aa=read_stage(lab,'hr',wid)
            if aa[0][0]!='COMPLETED' or aa[0][1:]!=a[0][1:] or aa[1:]!=a[1:]:raise RuntimeError('Sender reconciliation mismatch')
            report['checks']['sender_reconciled_without_readmission']=True
            base.cmd(dc+['up','-d','--no-build','--pull','never',*base.ROLES],lab);ports=ports_ready(dc,lab)
            data={'ticket':t,'grant':grant};path='/stage/payroll/recover-reference'
            auth=ResourceRequestSigner(key,'PAYROLL_SERVICE')
            call('payroll','recover-reference',data,403,auth=RequestSigner(key))
            call('payroll','recover-reference',data,403,auth=ResourceRequestSigner(key,'HR_SERVICE'))
            h=auth.sign('POST',path,canonical(data));result=call('payroll','recover-reference',data,200,headers=h)
            if set(result)!={'reference','stage','resource'} or result['stage']!='PAYROLL' or result['resource']!='PAYROLL_SERVICE':raise RuntimeError('Recovery response mismatch')
            ref=result['reference'];c=read_stage(lab,'payroll',wid)
            if c[0][1]!=digest(ref.encode()) or c[0][1]==b[0][1] or c[0][:1]+c[0][2:]!=b[0][:1]+b[0][2:] or c[1:]!=b[1:]:raise RuntimeError('Rotation state mismatch')
            call('payroll','recover-reference',data,403,headers=h)
            call('payroll','recover-reference',data,403,auth=auth)
            report['checks']['rotation_preserved_scope_and_expiry']=True
            notification=call('payroll','execute',{'ticket':t,'reference':ref},200)['reference']
            call('payroll','execute',{'ticket':t,'reference':ref},403)
            final=call('notification','execute',{'ticket':t,'reference':notification},200)
            if final!={'stage':'COMPLETED','status':'completed','notifications':'prepared','reference_status':'consumed'}:raise RuntimeError('Unexpected final output')
            receipt=call('notification','receipt',{'ticket':t,'reference':notification},200)
            pub=serialization.load_pem_public_key((lab/'deployment/flow-keys/public/notification_signing.pem').read_bytes())
            pub.verify(bytes.fromhex(receipt['signature']),canonical(receipt['payload']))
            if receipt['payload']!={'protocol':'OPAQRA-COMPLETION-V1','resource':'NOTIFICATION_SERVICE','workflow_id':wid,'operation':'prepare_bonus_notifications','status':'completed','notifications':'prepared','reference_status':'consumed','ticket_hash':digest(canonical(t)),'reference_hash':digest(notification.encode())}:raise RuntimeError('Receipt claims mismatch')
            base.verify_state(lab,t)
            for role in ('payroll','notification'):
                with closing(connect(lab/f'deployment/stage-state/{role}/stages.db','ro')) as db:
                    if db.execute('SELECT count(*) FROM atomic_handoffs').fetchone()!=(1,):raise RuntimeError('Unexpected atomic handoff count')
            report['checks']['exact_output_and_receipt']=True;report['finished']=True
            print('PASS - Uncertain HR reconciled; successor recovered; exact notification state verified')
        finally:session.close()
    except (Exception,KeyboardInterrupt) as exc:
        report['failure']=type(exc).__name__;print('HALTED:',type(exc).__name__,str(exc) if isinstance(exc,RuntimeError) else 'inspect private lab',file=sys.stderr)
    finally:
        if started:
            try:base.cmd(dc+['down','--remove-orphans'],lab,timeout=120);cleaned=True
            except Exception:print('Cleanup failed; inspect only project '+name,file=sys.stderr)
        else:cleaned=True
        report['containers_cleaned']=cleaned;report['image_tags']=tags
        with os.fdopen(os.open(PARENT/(name+'.json'),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'w') as out:json.dump(report,out,indent=2);out.write('\n')
        print('Report:',PARENT/(name+'.json'));print('Private lab retained:',lab)
    return 0 if report['finished'] and cleaned else 1

def main():
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True);g.add_argument('--check',action='store_true');g.add_argument('--execute',action='store_true');g.add_argument('--summary',action='store_true');a=p.parse_args()
    if a.check:preflight();print('RECOVERY LAB PREFLIGHT PASSED (read-only)');return 0
    if a.summary:
        for f in sorted(PARENT.glob('*.json')):print(json.dumps(json.loads(f.read_text()),indent=2))
        return 0
    return run()
if __name__=='__main__':raise SystemExit(main())
