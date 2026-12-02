"""Disposable multi-workload HTTP lab; no original runtime mounts or image tags."""
import argparse, hashlib, json, os, platform, shutil, subprocess, sys, tempfile, time, uuid
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
ROOT=Path(__file__).resolve().parents[3]; sys.path.insert(0,str(ROOT))
from opaqra_core.handoff import canonical, ResourceIdentity
from opaqra_core.proof import ResourceRequestSigner, RequestSigner
from opaqra_core.stage_bound import BoundedStageRegistry
from deployment.research.multi_workload.run_workloads import ROLES, PATHS, sha, require, query, populate, stats, check_source
from deployment.research.multi_workload.workloads import WORKLOADS, CASES, fixture, expected_rows
from deployment.research.distributed_workloads.service import post
REPORTS=Path.home()/'.opaqra-research'/'distributed-workloads'
ROLE_NAMES=('eligibility','calculation','notification')
BASE='deployment/research/'
PRIOR={BASE+'multi_workload/workloads.py':'4cc20a87bf10145c02aaee82d6161a65b17596afb61ddfec718a10fd6b44a25b',BASE+'multi_workload/run_workloads.py':'7985a20a78abf27239815a13fef9c2058c72610d86d886e0ea03e121c1f8518e',BASE+'multi_workload/test_workloads.py':'68e65983b44cc797217043a92b0a20894f0cac8c6ee34d5099581210dce43ea7'}
FILES=['opaqra_core/__init__.py','opaqra_core/handoff.py','opaqra_core/proof.py','opaqra_core/stage_registry.py','opaqra_core/stage_bound.py',BASE+'atomic_handoff/receiver.py',BASE+'multi_workload/workloads.py',BASE+'multi_workload/run_workloads.py',BASE+'distributed_workloads/service.py']
def sources():
    check_source()
    for p,h in PRIOR.items(): require(sha((ROOT/p).read_bytes())==h,'Prior experiment source mismatch: '+p)
    result={}
    for p in FILES+[BASE+'distributed_workloads/run_distributed.py',BASE+'distributed_workloads/test_distributed.py']:
        f=ROOT/p; require(f.is_file() and f.resolve()==f,'Unsafe source: '+p); result[p]=sha(f.read_bytes())
    return result

def keyfile(path,key,private=False):
    b=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()) if private else key.public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f:f.write(b)

class Lab:
    def __init__(self,root,workload,case):
        self.root=root; self.workload=workload;self.case=case;root.mkdir(mode=0o700)
        self.admin=Ed25519PrivateKey.generate();self.agent=Ed25519PrivateKey.generate(); ids=[ResourceIdentity(r) for r in ROLES]; self.tickets=[]; self.observations=[];self.probes=[]
        work=WORKLOADS[workload]; records=list(fixture(case));a,b=work.eligibility_fields
        schemas=[(f'id TEXT PRIMARY KEY,{a} INTEGER,{b} INTEGER',[x[:3] for x in records]),(f'id TEXT PRIMARY KEY,{work.amount_field} INTEGER',[(x[0],x[3]) for x in records]),('id TEXT PRIMARY KEY,name TEXT,recipient TEXT',[(x[0],x[4],x[5]) for x in records])]
        for i,role in enumerate(ROLE_NAMES):
            d=root/role;d.mkdir(mode=0o700);k=d/'keys';k.mkdir(mode=0o700);(d/'state').mkdir(mode=0o700)
            populate(d/'facts.db',*schemas[i]); (d/'facts.db').chmod(0o600)
            keyfile(k/'signing.pem',ids[i].signing_key,True);keyfile(k/'encryption.pem',ids[i].encryption_key,True)
            keyfile(k/'admin.pem',self.admin.public_key());keyfile(k/'agent.pem',self.agent.public_key())
            if i:keyfile(k/'previous.pem',ids[i-1].signing_public_key())
            if i<2:keyfile(k/'next.pem',ids[i+1].encryption_public_key())
    def ticket(self,**overrides):
        now=time.time(); c={'protocol':'OPAQRA-RESEARCH-WORKLOAD-V1','workload':self.workload,'case':self.case,'workflow_id':uuid.uuid4().hex,'principal':'AGENT001','agent_key_hash':sha(self.agent.public_key().public_bytes_raw()),'issued_at':now,'expires_at':now+300}; c.update(overrides)
        return {'payload':c,'signature':self.admin.sign(canonical(c)).hex()}
    def call(self,i,path,data,expected=200,signer=None,headers=None):
        if headers is None:headers=(signer or ResourceRequestSigner(self.agent,ROLES[i])).sign('POST',path,canonical(data))
        status,result=post(self.urls[i]+path,data,headers)
        require(status==expected,f'Unexpected status for {path}: expected {expected}, got {status}')
        return result
    def probe(self,name,i,path,data,expected,**kwargs):
        self.call(i,path,data,expected,**kwargs);self.probes.append({'name':name,'status':expected})
    def execute(self,negative=False):
        t=self.ticket(); data={'ticket':t}; self.tickets.append(t)
        if negative:
            other=next(n for n in WORKLOADS if n!=self.workload); other_case=next(c for c in CASES if c!=self.case)
            self.probe('unsigned',0,PATHS[0],data,401,headers={'Content-Type':'application/json'})
            self.probe('legacy proof',0,PATHS[0],data,401,signer=RequestSigner(self.agent))
            self.probe('wrong resource proof',0,PATHS[0],data,401,signer=ResourceRequestSigner(self.agent,ROLES[1]))
            self.probe('cross-workload signed ticket',0,PATHS[0],{'ticket':self.ticket(workload=other)},403)
            self.probe('cross-case signed ticket',0,PATHS[0],{'ticket':self.ticket(case=other_case)},403)
        responses=[]; start=time.perf_counter_ns()
        for j,i in enumerate((0,0,1,2)):
            data={'ticket':t} if j==0 else {'ticket':t,'reference':responses[-1]['reference']}
            responses.append(self.call(i,PATHS[j],data))
        elapsed=(time.perf_counter_ns()-start)/1e6
        for response,stage in zip(responses[:3],ROLE_NAMES):
            require(set(response)=={'reference','stage'} and response['stage']==stage and isinstance(response['reference'],str) and response['reference'].startswith('opq_stage_') and len(response['reference'])==53,'Response shape')
        require(len({r['reference'] for r in responses[:3]})==3 and responses[3]=={'status':'completed','notifications':'prepared'},'Response mismatch')
        if negative:
            self.probe('duplicate initialization',0,PATHS[0],{'ticket':t},403)
            for i in range(3):self.probe('consumed '+ROLE_NAMES[i],i,PATHS[i+1],{'ticket':t,'reference':responses[i]['reference']},403)
        self.observations.append({'latency_ms':elapsed,'response_bytes':sum(len(canonical(r)) for r in responses),'notifications':len(expected_rows(self.workload,self.case))})
    def verify(self):
        for i,role in enumerate(ROLE_NAMES):
            db=self.root/role/'state'/'stages.db'; expected=[];admissions=[];outbox=[];handoffs=[]
            for t in self.tickets:
                w=t['payload']['workflow_id'];expected.append((w,'COMPLETED','{}',sha(canonical(t)),'AGENT001'));admissions.append((w,'AGENT001',ROLES[i],BoundedStageRegistry.POLICY[ROLES[i]]))
                if i==2:outbox.extend((w,*row) for row in expected_rows(self.workload,self.case))
                if i:handoffs.append((ROLES[i-1],w))
            for sql,rows in [('SELECT workflow_id,status,payload,ticket_hash,principal FROM stages',expected),('SELECT workflow_id,principal,resource,action FROM bound_admissions',admissions),('SELECT workflow_id,employee_id,recipient,message,status FROM outbox',outbox)]+([('SELECT sender,workflow_id FROM atomic_handoffs',handoffs)] if i else []):
                require(sorted(query(db,sql))==sorted(rows),'Persistent state mismatch: '+role)
    def service_args(self,i,container=False):
        d=self.root/ROLE_NAMES[i]
        return ['--index',str(i),'--workload',self.workload,'--case',self.case,'--facts','/facts.db' if container else str(d/'facts.db'),'--keys','/keys' if container else str(d/'keys'),'--state','/state' if container else str(d/'state')]

def spec(lab,image):
    services={}; networks={}
    for i,role in enumerate(ROLE_NAMES):
        d=lab.root/role; nets=[role+'-entry'];networks[nets[0]]={}
        if i:nets.append('link'+str(i-1));networks['link'+str(i-1)]={'internal':True}
        if i<2:nets.append('link'+str(i));networks['link'+str(i)]={'internal':True}
        mounts=[{'type':'bind','source':str(d/f),'target':dst,'read_only':ro,'bind':{'create_host_path':False}} for f,dst,ro in [('facts.db','/facts.db',True),('keys','/keys',True),('state','/state',False)]]
        args=['python','-B','-m','deployment.research.distributed_workloads.service']+lab.service_args(i,True)+['--host','0.0.0.0','--port','8080']
        if i<2:args+=['--peer','http://'+ROLE_NAMES[i+1]+':8080']
        services[role]={'image':image,'user':f'{os.getuid()}:{os.getgid()}','read_only':True,'tmpfs':['/tmp'],'cap_drop':['ALL'],'security_opt':['no-new-privileges:true'],'mem_limit':'256m','pids_limit':64,'restart':'no','environment':{'PYTHONDONTWRITEBYTECODE':'1','HOME':'/tmp'},'command':args,'ports':['127.0.0.1::8080'],'volumes':mounts,'networks':nets}
    return {'services':services,'networks':networks}

def cmd(args,timeout=120,capture=False):
    env={k:v for k,v in os.environ.items() if not k.startswith('COMPOSE_') and k not in ('DOCKER_HOST','DOCKER_CONTEXT')}
    return subprocess.run(args,env=env,check=True,timeout=timeout,text=True,stdout=subprocess.PIPE if capture else None).stdout

def docker_check():
    require(os.getuid()!=0 and not os.getenv('DOCKER_HOST') and not os.getenv('DOCKER_CONTEXT'),'Use non-root local Docker context, without overrides')
    context=cmd(['docker','context','show'],capture=True).strip(); info=json.loads(cmd(['docker','context','inspect',context],capture=True))[0]
    require(info['Endpoints']['docker']['Host'].startswith('unix://'),'Remote Docker refused')
    cmd(['docker','info','--format','{{.ServerVersion}}'],capture=True);cmd(['docker','compose','version'],capture=True)

def build(context,image):
    context.mkdir()
    for f in FILES:
        dst=context/f;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/f,dst)
    (context/'Dockerfile').write_text('FROM python:3.12-slim\nWORKDIR /app\nRUN pip install --no-cache-dir cryptography\nCOPY opaqra_core /app/opaqra_core\nCOPY deployment /app/deployment\n')
    cmd(['docker','build','-t',image,str(context)],timeout=1800)

def ready(lab):
    opener=build_opener(ProxyHandler({})); deadline=time.monotonic()+30
    for i,url in enumerate(lab.urls):
        while True:
            try:
                with opener.open(url+'/health',timeout=2) as r: require(json.load(r)=={'role':ROLES[i],'workload':lab.workload,'case':lab.case},'Wrong service')
                break
            except OSError:
                if time.monotonic()>deadline:raise RuntimeError('Service not ready') from None
                time.sleep(.1)

def run_group(lab,image,project,n):
    cf=lab.root/'compose.json';cf.write_text(json.dumps(spec(lab,image)));dc=['docker','compose','-p',project,'-f',str(cf)]
    cmd(dc+['config','--quiet']); cleaned=False
    try:
        cmd(dc+['up','-d','--no-build','--pull','never']);lab.urls=[]
        for role in ROLE_NAMES:
            address=cmd(dc+['port',role,'8080'],capture=True).strip();require(address.startswith('127.0.0.1:'),'Unexpected published address');lab.urls.append('http://'+address)
        ready(lab)
        for i in range(n):lab.execute(negative=i==0)
        cmd(dc+['stop']);lab.verify()
    finally:
        cmd(dc+['down','--remove-orphans']);cleaned=True
    return {'workload':lab.workload,'case':lab.case,'completed':len(lab.observations),'exact':len(lab.observations),'restricted':len(lab.observations),'notifications':sum(r['notifications'] for r in lab.observations),'observations':lab.observations,'probes':lab.probes,'containers_cleaned':cleaned}

def main():
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True);g.add_argument('--check',action='store_true');g.add_argument('--execute',type=int,choices=(1,2,3));g.add_argument('--summary',action='store_true');a=p.parse_args()
    if a.summary:
        path=max(REPORTS.glob('*.json'),key=lambda x:x.stat().st_mtime_ns);print(path.name);r=json.loads(path.read_text());r.pop('groups',None);print(json.dumps(r,indent=2));return
    hashes=sources();require(cmd(['git','-C',str(ROOT),'branch','--show-current'],capture=True).strip()=='research/core-hardening','Wrong worktree');docker_check()
    if a.check: print('DISTRIBUTED WORKLOAD PREFLIGHT PASSED (read-only)');return
    name='opaqra-mw-'+uuid.uuid4().hex[:12];REPORTS.mkdir(mode=0o700,parents=True,exist_ok=True);root=REPORTS/name;root.mkdir(mode=0o700);image=name+':local';path=REPORTS/(name+'.json')
    report={'revision':'28.7.2-http-adapter','source_sha256':hashes,'project':name,'image':image,'platform':platform.platform(),'planned_per_case':a.execute,'finished':False,'failure':None,'groups':[],'results':{},'scope':'Synthetic HTTP research adapter; independent Docker groups per case, same legacy role/action labels; no LLM or recovery. Timed four HTTP calls including internal handoffs; excludes provisioning and probes.'}
    def save():
        temp=path.with_suffix('.tmp');fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        with os.fdopen(fd,'w') as f:json.dump(report,f,indent=2)
        os.replace(temp,path)
    try:
        build(root/'source',image);report['image_id']=cmd(['docker','image','inspect','--format','{{.Id}}',image],capture=True).strip()
        for name_ in WORKLOADS:
            for case in CASES:
                lab=Lab(root/(name_+'-'+case),name_,case);group=run_group(lab,image,name+'-'+str(len(report['groups'])),a.execute);report['groups'].append(group);print('PASS',name_,case,group['completed'],flush=True);save()
        report['finished']=True
    except BaseException as e:
        report['failure']=type(e).__name__;raise
    finally:
        for w in WORKLOADS:
            groups=[g for g in report['groups'] if g['workload']==w];obs=[x for g in groups for x in g['observations']]
            report['results'][w]={k:sum(g[k] for g in groups) for k in ('completed','exact','restricted','notifications')};report['results'][w].update({'case_counts':{g['case']:g['completed'] for g in groups},'latency_ms':stats([x['latency_ms'] for x in obs]),'response_bytes':stats([x['response_bytes'] for x in obs]),'negative_probes':sum(len(g['probes']) for g in groups)})
        save();print('Report:',path,flush=True)
    print(json.dumps(report['results'],indent=2))
if __name__=='__main__':main()
