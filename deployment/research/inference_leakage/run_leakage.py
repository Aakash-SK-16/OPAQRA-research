"""Synthetic, authorized loopback HTTP experiment. No original deployment access."""
import argparse
import hashlib
import json
import os
import platform
import random
import select
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import closing, contextmanager, ExitStack
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from deployment.research.distributed_workloads.run_distributed import Lab, ROLE_NAMES, sources, ready
from deployment.research.multi_workload.run_workloads import PATHS, ROLES, query, require
from deployment.research.multi_workload.workloads import expected_rows
from deployment.research.distributed_workloads.service import NoRedirect
from opaqra_core.handoff import canonical
from opaqra_core.proof import ResourceRequestSigner
from opaqra_core.stage_bound import BoundedStageRegistry

REPORTS = Path.home()/'.opaqra-research'/'inference-leakage'
SEED = 287201
def check_source():
    expected = json.loads(Path(__file__).with_name('source_manifest.json').read_text())
    require(sources() == expected, 'Source revision mismatch')
    return expected

def prepare(path, secret):
    require(secret in (0,1), 'Invalid synthetic bit')
    lab = Lab(path, 'hr_bonus', 'mixed')
    with closing(sqlite3.connect(path/'eligibility'/'facts.db')) as c,c:
        c.execute("UPDATE facts SET performance_qualified=? WHERE id='R01'", (secret,))
    return lab

@contextmanager
def running(lab):
    processes = []
    lab.urls = ['']*3
    try:
        for i in reversed(range(3)):
            args = [sys.executable,'-B','-m','deployment.research.distributed_workloads.service'] + lab.service_args(i)
            if i < 2: args += ['--peer',lab.urls[i+1]]
            p = subprocess.Popen(args,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            processes.append(p)
            require(bool(select.select([p.stdout],[],[],15)[0]), 'Startup timeout')
            port = int(p.stdout.readline())
            lab.urls[i] = f'http://127.0.0.1:{port}'
        ready(lab)
        yield lab
    finally:
        for p in processes:
            p.terminate()
        for p in processes:
            try: p.wait(timeout=5)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
            p.stdout.close()

def observe(lab):
    ticket = lab.ticket()
    lab.tickets.append(ticket)
    responses, metadata, times = [], [], []
    for j,i in enumerate((0,0,1,2)):
        data = {'ticket':ticket}
        if j: data['reference'] = responses[-1]['reference']
        body = canonical(data)
        start = time.perf_counter_ns()
        headers = ResourceRequestSigner(lab.agent,ROLES[i]).sign('POST',PATHS[j],body)
        request = Request(lab.urls[i]+PATHS[j],body,headers,method='POST')
        with build_opener(ProxyHandler({}),NoRedirect()).open(request,timeout=10) as r:
            raw = r.read(65537)
            status = r.status
            length = int(r.headers['Content-Length'])
        times.append((time.perf_counter_ns()-start)/1e6)
        result = json.loads(raw)
        require(status==200 and length==len(raw), 'Unexpected response metadata')
        if j<3:
            require(set(result)=={'reference','stage'} and result['stage']==ROLE_NAMES[j] and isinstance(result['reference'],str) and result['reference'].startswith('opq_stage_') and len(result['reference'])==53,'Restricted response mismatch')
        else:
            require(result=={'status':'completed','notifications':'prepared'},'Final response mismatch')
        responses.append(result)
        metadata.append({'status':status,'body_bytes':len(raw),'shape':sorted(result),'stage':result.get('stage')})
    require(len({r['reference'] for r in responses[:3]})==3,'Reference uniqueness')
    return {'total_ms':sum(times),'stage_ms':times,'metadata':metadata,'body_bytes':sum(m['body_bytes'] for m in metadata)}

def verify(lab,secret):
    for i,role in enumerate(ROLE_NAMES):
        db=lab.root/role/'state'/'stages.db'
        stages=[]; admissions=[]; outbox=[]; handoffs=[]
        for ticket in lab.tickets:
            w=ticket['payload']['workflow_id']
            stages.append((w,'COMPLETED','{}',hashlib.sha256(canonical(ticket)).hexdigest(),'AGENT001'))
            admissions.append((w,'AGENT001',ROLES[i],BoundedStageRegistry.POLICY[ROLES[i]]))
            if i:
                handoffs.append((ROLES[i-1],w))
            if i==2:
                outbox.extend((w,*row) for row in expected_rows('hr_bonus','mixed') if secret or row[0]!='R01')
        checks=[('SELECT workflow_id,status,payload,ticket_hash,principal FROM stages',stages),
                ('SELECT workflow_id,principal,resource,action FROM bound_admissions',admissions),
                ('SELECT workflow_id,employee_id,recipient,message,status FROM outbox',outbox)]
        if i: checks.append(('SELECT sender,workflow_id FROM atomic_handoffs',handoffs))
        for sql,expected in checks:
            require(sorted(query(db,sql))==sorted(expected),'Exact persistent state mismatch')
    return len(lab.tickets)

def pair(rng):
    # Start independent service groups in randomized order; interleave observations.
    with tempfile.TemporaryDirectory(prefix='opaqra-inference-') as d:
        order=[0,1]; rng.shuffle(order)
        labs={b:prepare(Path(d)/str(b),b) for b in order}
        result={str(b):[] for b in order}
        with ExitStack() as stack:
            for b in order: stack.enter_context(running(labs[b]))
            for j in range(3):
                order=[0,1];rng.shuffle(order)
                for b in order:result[str(b)].append(observe(labs[b]))
        for b in (0,1):require(verify(labs[b],b)==3,'Incomplete state')
        return result

def score(values, threshold, direction):
    return [(int(direction*(x-threshold)>0),y) for x,y in values]

def accuracy(predictions):
    return sum(p==y for p,y in predictions)/len(predictions)

def fit(values):
    unique=sorted(set(x for x,y in values))
    thresholds=[unique[0]-1,*( (a+b)/2 for a,b in zip(unique,unique[1:]) ),unique[-1]+1]
    return max(((accuracy(score(values,t,d)),t,d) for t in thresholds for d in (1,-1)),key=lambda x:x[0])

def auc(values,direction):
    a=[direction*x for x,y in values if y==1]; b=[direction*x for x,y in values if y==0]
    return sum((x>z)+.5*(x==z) for x in a for z in b)/(len(a)*len(b))

def analyze(pairs):
    require(len(pairs)>=6,'At least six complete pairs required')
    indices=list(range(len(pairs)));random.Random(SEED+1).shuffle(indices)
    split=2*len(indices)//3; train,test=indices[:split],indices[split:]
    def points(indices,k):
        return [(statistics.mean(pairs[i][str(b)][j]['total_ms'] for j in range(k)),b) for i in indices for b in (0,1)]
    results={}
    for k in (1,3):
        training=points(train,k); testing=points(test,k)
        train_acc,threshold,direction=fit(training)
        results[str(k)]={'train_accuracy':train_acc,'heldout_accuracy':accuracy(score(testing,threshold,direction)),
                         'heldout_auc':auc(testing,direction),'heldout_groups':len(testing),'threshold_ms':threshold,'direction':direction}
    differences=[statistics.mean(r['total_ms'] for r in p['1'])-statistics.mean(r['total_ms'] for r in p['0']) for p in pairs]
    # Paired randomization test for the mean difference (two-sided); exploratory.
    observed=abs(statistics.mean(differences));rng=random.Random(SEED+2);extreme=0
    for _ in range(9999):
        v=abs(sum(x*rng.choice((-1,1)) for x in differences)/len(differences))
        extreme+=v>=observed-1e-12
    rows=[r for p in pairs for b in ('0','1') for r in p[b]]
    metadata={json.dumps(r['metadata'],sort_keys=True) for r in rows}
    return {'pairs':len(pairs),'workflows':len(rows),'train_pairs':len(train),'test_pairs':len(test),
            'metadata_patterns':len(metadata),'response_body_sizes':sorted({r['body_bytes'] for r in rows}),
            'mean_latency_ms_by_bit':{b:statistics.mean(r['total_ms'] for p in pairs for r in p[b]) for b in ('0','1')},
            'paired_mean_difference_ms':statistics.mean(differences),'paired_median_difference_ms':statistics.median(differences),
            'exploratory_paired_randomization_p':(extreme+1)/10000,'timing_classifier':results}

def main():
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--check',action='store_true');g.add_argument('--execute',type=int);g.add_argument('--summary',action='store_true');a=p.parse_args()
    if a.summary:
        f=max(REPORTS.glob('*.json'),key=lambda x:x.stat().st_mtime_ns);r=json.loads(f.read_text());r.pop('pairs',None);print(f.name);print(json.dumps(r,indent=2));return
    hashes=check_source();print('LEAKAGE SOURCE VERIFIED:',len(hashes),'files',flush=True)
    if a.check:return
    if not 6<=a.execute<=200:p.error('pairs must be 6..200')
    REPORTS.mkdir(mode=0o700,parents=True,exist_ok=True)
    path=REPORTS/(uuid.uuid4().hex+'.json')
    report={'revision':'28.8.1-synthetic-timing','finished':False,'failure':None,'planned_pairs':a.execute,'source_sha256':hashes,'experiment_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')},'platform':platform.platform(),'python':platform.python_version(),'seed':SEED,'pairs':[],'scope':'Synthetic HR bit; same public workload/case; paired independent service-process groups with three authorized workflows each; local loopback HTTP; no Docker, LLM, real records, packet capture or recovery. Timing includes signing and four HTTP calls; preparation excluded.'}
    def save():
        tmp=path.with_suffix('.tmp')
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        with os.fdopen(fd,'w') as f:json.dump(report,f,indent=2)
        os.replace(tmp,path)
    rng=random.Random(SEED)
    try:
        for i in range(a.execute):
            report['pairs'].append(pair(rng));save()
            if (i+1)%5==0 or i+1==a.execute:print(f'Verified {i+1}/{a.execute} paired groups',flush=True)
        report['results']=analyze(report['pairs']);report['finished']=True
    except BaseException as e:
        report['failure']=type(e).__name__;raise
    finally:
        save();print('Report:',path,flush=True)
    print(json.dumps(report['results'],indent=2))
if __name__=='__main__':main()
