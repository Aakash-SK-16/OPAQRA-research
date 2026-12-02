"""Core-reuse experiment; no network, model inference, or live OPAQRA state."""
import argparse
import hashlib
import json
import os
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
import uuid
from contextlib import closing
from pathlib import Path
from importlib.metadata import version
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from opaqra_core.handoff import canonical, ResourceIdentity, HandoffEngine
from opaqra_core.proof import ResourceRequestSigner, ResourceRequestVerifier
from opaqra_core.stage_bound import BoundedStageRegistry
from deployment.research.atomic_handoff.receiver import AtomicReceiver
from deployment.research.multi_workload.workloads import WORKLOADS, CASES, fixture, expected_rows

ROLES=('HR_SERVICE','PAYROLL_SERVICE','NOTIFICATION_SERVICE')
ACTIONS=('calculate_bonus','prepare_notifications')
PATHS=('/stage/hr/start','/stage/hr/execute','/stage/payroll/execute','/stage/notification/execute')
REPORTS=Path.home()/'.opaqra-research'/'multi-workload'

def sha(data): return hashlib.sha256(data).hexdigest()
def require(ok, reason):
    if not ok: raise ValueError(reason)

def check_source():
    manifest=json.loads(Path(__file__).with_name('source_manifest.json').read_text())
    for path, expected in manifest.items():
        require(sha((ROOT/path).read_bytes())==expected, 'Source mismatch: '+path)
    return manifest

def query(path, sql, args=()):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as conn:
        return conn.execute(sql,args).fetchall()

def populate(path, schema, rows):
    with closing(sqlite3.connect(path)) as c,c:
        c.execute('CREATE TABLE facts ('+schema+')')
        c.executemany('INSERT INTO facts VALUES ('+','.join('?' for _ in rows[0])+')',rows)

class Lab:
    """Trusted local harness dispatches fixed calls; not a sandbox or HTTP service."""
    def __init__(self, root, name, case):
        self.root=root; self.work=WORKLOADS[name]; self.case=case
        self.admin=Ed25519PrivateKey.generate(); self.agent=Ed25519PrivateKey.generate()
        self.workflow=uuid.uuid4().hex
        self.ids=[ResourceIdentity(r) for r in ROLES]
        self.sign=[ResourceRequestSigner(self.agent,r) for r in ROLES]
        self.verify=[ResourceRequestVerifier(self.agent.public_key(),root/f'nonce{i}.db',r) for i,r in enumerate(ROLES)]
        self.db=[root/f'stages{i}.db' for i in range(3)]
        self.receivers=[AtomicReceiver.create(self.db[i],self.ids[i],self.ids[i-1].signing_public_key()) for i in (1,2)]
        self.reg=[BoundedStageRegistry(self.db[0],ROLES[0])]+[r.registry for r in self.receivers]
        self.engines=[HandoffEngine(self.ids[i],root/f'seal{i}.db') for i in (0,1)]
        self.facts=[root/f'facts{i}.db' for i in range(3)]
        records=list(fixture(case)); a,b=self.work.eligibility_fields
        populate(self.facts[0],f'id TEXT PRIMARY KEY,{a} INTEGER,{b} INTEGER',[x[:3] for x in records])
        populate(self.facts[1],f'id TEXT PRIMARY KEY,{self.work.amount_field} INTEGER',[(x[0],x[3]) for x in records])
        populate(self.facts[2],'id TEXT PRIMARY KEY,name TEXT,recipient TEXT',[(x[0],x[4],x[5]) for x in records])
        now=time.time()
        self.claims={'protocol':'OPAQRA-RESEARCH-WORKLOAD-V1','workload':name,'case':case,'workflow_id':self.workflow,
                     'principal':'AGENT001','agent_key_hash':sha(self.agent.public_key().public_bytes_raw()),'issued_at':now,'expires_at':now+300}
        self.ticket={'payload':self.claims.copy(),'signature':self.admin.sign(canonical(self.claims)).hex()}
        self.ticket_hash=sha(canonical(self.ticket))
        self.responses=[]
    def authorize(self,ticket):
        require(isinstance(ticket,dict) and set(ticket)=={'payload','signature'},'Ticket shape')
        claims=ticket['payload']
        self.admin.public_key().verify(bytes.fromhex(ticket['signature']),canonical(claims))
        require(claims==self.claims and claims['issued_at']<=time.time()<claims['expires_at'],'Ticket scope or expiry')
        return claims
    def call(self,index,path,body,headers):
        # Verify before dispatch; use fixed endpoint and recipient, not caller-supplied selectors.
        require((index,path) in ((0,PATHS[0]),(0,PATHS[1]),(1,PATHS[2]),(2,PATHS[3])),'Unknown route')
        require(self.verify[index].verify('POST',path,body,headers)[0],'Invalid proof')
        data=json.loads(body); require(set(data)==({'ticket'} if path==PATHS[0] else {'ticket','reference'}),'Body shape')
        c=self.authorize(data['ticket']); w=c['workflow_id']; t=sha(canonical(data['ticket'])); p=c['principal']; exp=c['expires_at']
        if path==PATHS[0]:
            return {'reference':self.reg[0].issue(w,t,p,{},exp),'stage':'eligibility'}
        payload=self.reg[index].consume(data['reference'],w,t,p)
        try:
            if index==0:
                a,b=self.work.eligibility_fields
                ids=[r[0] for r in query(self.facts[0],f'SELECT id FROM facts WHERE {a}=1 AND {b}=1 ORDER BY id')]
                outgoing={'ids':ids}
            elif index==1:
                require(set(payload)=={'ids'},'Bad eligibility payload')
                awards=[]
                for record in payload['ids']:
                    amount=self.work.calculate(query(self.facts[1],f'SELECT {self.work.amount_field} FROM facts WHERE id=?',(record,))[0][0])
                    if amount>0: awards.append({'id':record,'amount':amount})
                outgoing={'awards':awards}
            else:
                require(set(payload)=={'awards'},'Bad calculation payload')
                items=[]
                for row in payload['awards']:
                    name,recipient=query(self.facts[2],'SELECT name,recipient FROM facts WHERE id=?',(row['id'],))[0]
                    items.append({'employee_id':row['id'],'recipient':recipient,'message':f'{name}: {self.work.message_label} {row["amount"]} minor units.'})
                self.reg[index].complete(w,items)
                return {'status':'completed','notifications':'prepared'}
            envelope=self.engines[index].seal(ROLES[index+1],self.ids[index+1].encryption_public_key(),w,ACTIONS[index],outgoing)
            # Revalidate the same research ticket at the recipient before atomic issue.
            self.authorize(data['ticket'])
            ref=self.receivers[index].receive(envelope,w,t,p,exp)
            self.reg[index].complete(w)
            return {'reference':ref,'stage':('calculation','notification')[index]}
        except Exception:
            self.reg[index].fail(w)
            raise
    def request(self,index,path,ref=None,ticket=None):
        data={'ticket':self.ticket if ticket is None else ticket}
        if ref is not None:data['reference']=ref
        body=canonical(data); h=self.sign[index].sign('POST',path,body)
        return self.call(index,path,body,h)
    def execute(self):
        start=time.perf_counter_ns()
        for i,index in enumerate((0,0,1,2)):
            result=self.request(index,PATHS[i],None if i==0 else self.responses[-1]['reference'])
            self.responses.append(result)
        elapsed=(time.perf_counter_ns()-start)/1e6
        self.check_state()
        return {'latency_ms':round(elapsed,6),'response_bytes':sum(len(canonical(r)) for r in self.responses),
                'notifications':len(expected_rows(self.work.name,self.case)),'exact':True,'restricted_responses':True}
    def check_state(self):
        require(len(self.responses)==4,'Incomplete response sequence')
        for result,stage in zip(self.responses[:3],('eligibility','calculation','notification')):
            require(set(result)=={'reference','stage'} and result['stage']==stage and isinstance(result['reference'],str) and result['reference'].startswith('opq_stage_') and len(result['reference'])==53,'Response allowlist')
        require(len({r['reference'] for r in self.responses[:3]})==3,'Reference uniqueness')
        require(self.responses[3]=={'status':'completed','notifications':'prepared'},'Final response shape')
        for i,path in enumerate(self.db):
            require(query(path,'SELECT workflow_id,status,payload,ticket_hash,principal FROM stages')==[(self.workflow,'COMPLETED','{}',self.ticket_hash,'AGENT001')],'Stage state mismatch')
            require(query(path,'SELECT workflow_id,principal,resource,action FROM bound_admissions')==[(self.workflow,'AGENT001',ROLES[i],BoundedStageRegistry.POLICY[ROLES[i]])],'Admission mismatch')
            require(query(path,'SELECT employee_id,recipient,message,status FROM outbox ORDER BY employee_id')==(expected_rows(self.work.name,self.case) if i==2 else []),'Exact outbox mismatch')
            if i: require(query(path,'SELECT sender,workflow_id FROM atomic_handoffs')==[(ROLES[i-1],self.workflow)],'Handoff mismatch')

def trial(name,case):
    with tempfile.TemporaryDirectory(prefix='opaqra-workload-') as d:
        return Lab(Path(d),name,case).execute()

def stats(values):
    return {'n':len(values),'min':min(values),'median':statistics.median(values),'max':max(values)} if values else {'n':0}

def save(report):
    REPORTS.mkdir(mode=0o700,parents=True,exist_ok=True)
    path=REPORTS/(uuid.uuid4().hex+'.json')
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as f:json.dump(report,f,indent=2)
    return path

def main():
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--check',action='store_true');g.add_argument('--execute',type=int);g.add_argument('--summary',action='store_true');a=p.parse_args()
    if a.summary:
        path=max(REPORTS.glob('*.json'),key=lambda x:x.stat().st_mtime_ns);report=json.loads(path.read_text());report.pop('observations',None);print(path.name);print(json.dumps(report,indent=2));return
    manifest=check_source();print('CORE SOURCE VERIFIED: '+str(len(manifest))+' files',flush=True)
    if a.check:return
    if not 1<=a.execute<=10000:p.error('iterations must be 1..10000 per workload')
    report={'revision':'28.7.1-core-reuse','planned_per_workload':a.execute,'finished':False,'failure':None,'source_sha256':manifest,'experiment_sha256':{x.name:sha(x.read_bytes()) for x in Path(__file__).parent.glob('*.py')},'environment':{'platform':platform.platform(),'python':platform.python_version(),'cryptography':version('cryptography'),'sqlite':sqlite3.sqlite_version},'observations':[],'scope':'Local trusted in-process adapter; independent per-trial keys/state; fixed legacy role/action labels; no HTTP, Docker, LLM or recovery test.'}
    try:
        names=list(WORKLOADS);cases=list(CASES)
        for i in range(a.execute):
            for name in names[i%len(names):]+names[:i%len(names)]:
                case=cases[i%len(cases)];report['observations'].append({'workload':name,'case':case,**trial(name,case)})
        report['finished']=True
    except (Exception,KeyboardInterrupt) as e:
        report['failure']=type(e).__name__
    finally:
        report['results']={}
        for name in WORKLOADS:
            rows=[r for r in report['observations'] if r['workload']==name]
            report['results'][name]={'completed':len(rows),'exact':sum(r['exact'] for r in rows),'restricted_responses':sum(r['restricted_responses'] for r in rows),'notifications':sum(r['notifications'] for r in rows),'case_counts':{c:sum(r['case']==c for r in rows) for c in CASES},'latency_ms':stats([r['latency_ms'] for r in rows]),'response_bytes':stats([r['response_bytes'] for r in rows])}
        path=save(report);print('Report:',path);report.pop('observations');print(json.dumps(report,indent=2))
    if not report['finished']:raise SystemExit(1)
if __name__=='__main__':main()
