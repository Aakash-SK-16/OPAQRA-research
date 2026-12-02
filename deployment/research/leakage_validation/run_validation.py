"""Read-only reanalysis and optional fresh synthetic HTTP replication."""
import argparse
import hashlib
import json
import math
import os
import platform
import random
import statistics as st
import sys
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from deployment.research.inference_leakage import run_leakage as base

ORIGINAL='d76b27208eff4c3087c862e9fbf525f2.json'
REPORTS=Path.home()/'.opaqra-research'/'leakage-validation'
SEED=288202
EXPECTED={'run_leakage.py':'35ff84fb469356ee8b7f7f2e45146f936567436c4fd61dbac4d9c109236a7d69','test_leakage.py':'3e2a52656d462598fa495ccf3b13cd656e1a87180d6988a7a4ebd6757b130573'}
LOCKED={'1':(79.74783400000001,-1),'3':(55.68388866666666,1)}
NBOOT=2000
NPERM=9999

def require(ok,msg):
    if not ok: raise ValueError(msg)

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def source_check():
    hashes=base.check_source()
    require(all(digest(Path(base.__file__).with_name(n))==h for n,h in EXPECTED.items()),'Leakage experiment source mismatch')
    return hashes

def validate_pairs(pairs):
    require(isinstance(pairs,list) and len(pairs)>=6,'Too few complete pairs')
    for p in pairs:
        require(set(p)=={'0','1'} and all(len(p[b])==3 for b in p),'Incomplete pair')
        for b in p:
            for r in p[b]:
                t=r['stage_ms']; total=r['total_ms']; m=r['metadata']
                require(len(t)==4 and all(math.isfinite(x) and x>=0 for x in t) and math.isfinite(total) and math.isclose(sum(t),total,rel_tol=1e-9,abs_tol=1e-8),'Invalid timing')
                require(len(m)==4 and all(x['status']==200 and isinstance(x['body_bytes'],int) and x['body_bytes']>0 for x in m),'Invalid response metadata')
                require(r['body_bytes']==sum(x['body_bytes'] for x in m),'Body size mismatch')
    return pairs

def load_original(path,hashes):
    r=json.loads(path.read_text())
    require(r['revision']=='28.8.1-synthetic-timing' and r['finished'] is True and r['failure'] is None and r['planned_pairs']==30 and r['seed']==base.SEED,'Wrong or incomplete baseline report')
    require(r['source_sha256']==hashes and r['experiment_sha256']==EXPECTED,'Report provenance mismatch')
    pairs=validate_pairs(r['pairs']);require(len(pairs)==30,'Baseline pair count mismatch')
    recomputed=base.analyze(pairs)
    require(recomputed==r['results'],'Original report results do not reproduce')
    for k,(t,d) in LOCKED.items():
        c=recomputed['timing_classifier'][k]
        require(math.isclose(t,c['threshold_ms'],abs_tol=1e-10) and d==c['direction'],'Locked classifier mismatch')
    return pairs

def percentile(xs,p):
    xs=sorted(xs); pos=(len(xs)-1)*p; i=int(pos); j=min(i+1,len(xs)-1)
    return xs[i]+(xs[j]-xs[i])*(pos-i)

def bootstrap(items,fn,seed):
    rng=random.Random(seed); n=len(items)
    draws=[fn([items[rng.randrange(n)] for _ in range(n)]) for _ in range(NBOOT)]
    return [percentile(draws,.025),percentile(draws,.975)]

def randomization(xs,seed):
    rng=random.Random(seed); obs=abs(st.mean(xs));n=len(xs)
    hits=sum(abs(sum(x*rng.choice((-1,1)) for x in xs)/n)>=obs-1e-12 for _ in range(NPERM))
    return (hits+1)/(NPERM+1)

def holm(ps):
    out={}; running=0
    for i,(k,v) in enumerate(sorted(ps.items(),key=lambda kv:kv[1])):
        running=max(running,min(1,v*(len(ps)-i)));out[k]=running
    return out

def timing(pairs):
    validate_pairs(pairs)
    names=['start','eligibility','calculation','notification','total']
    out={}
    for i,k in enumerate(names):
        def value(r): return r['total_ms'] if i==4 else r['stage_ms'][i]
        ds=[st.mean(value(r) for r in p['1'])-st.mean(value(r) for r in p['0']) for p in pairs]
        out[k]={'mean_difference_ms':st.mean(ds),'median_difference_ms':st.median(ds),'paired_bootstrap_mean_ci95_ms':bootstrap(ds,st.mean,SEED+i),'randomization_p':randomization(ds,SEED+20+i)}
    for k,p in holm({k:out[k]['randomization_p'] for k in names[:-1]}).items():out[k]['holm_adjusted_p_four_stages']=p
    rows=[r for p in pairs for b in ('0','1') for r in p[b]]
    return {'pairs':len(pairs),'workflows':len(rows),'timing':out,'metadata_patterns':len({json.dumps(r['metadata'],sort_keys=True) for r in rows}),'body_sizes':sorted({r['body_bytes'] for r in rows})}

def classify(pairs, k, threshold, direction):
    # A whole paired block stays together for uncertainty resampling.
    groups=[[(st.mean(r['total_ms'] for r in p[str(b)][:k]),b) for b in (0,1)] for p in pairs]
    def flat(g):return [x for block in g for x in block]
    def acc(g):return base.accuracy(base.score(flat(g),threshold,direction))
    def auc(g):return base.auc(flat(g),direction)
    return {'groups':2*len(groups),'threshold_ms':threshold,'direction':direction,'accuracy':acc(groups),'auc':auc(groups),'accuracy_pair_bootstrap_ci95':bootstrap(groups,acc,SEED+50+k),'auc_pair_bootstrap_ci95':bootstrap(groups,auc,SEED+60+k)}

def summarize(pairs,original=False):
    r=timing(pairs)
    evaluation=pairs
    if original:
        ix=list(range(len(pairs)));random.Random(base.SEED+1).shuffle(ix)
        evaluation=[pairs[i] for i in ix[2*len(ix)//3:]]
    r['locked_classifier']={str(k):classify(evaluation,k,*LOCKED[str(k)]) for k in (1,3)}
    return r

def save(path,report):
    tmp=path.with_suffix('.tmp')
    with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:
        json.dump(report,f,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def main():
    parser=argparse.ArgumentParser();g=parser.add_mutually_exclusive_group(required=True)
    g.add_argument('--check',action='store_true');g.add_argument('--analyze',action='store_true');g.add_argument('--execute',type=int);g.add_argument('--summary',action='store_true');a=parser.parse_args()
    if a.summary:
        p=max(REPORTS.glob('*.json'),key=lambda p:p.stat().st_mtime_ns);r=json.loads(p.read_text());r.pop('replication_pairs',None);print(p.name);print(json.dumps(r,indent=2));return
    hashes=source_check();old=base.REPORTS/ORIGINAL; pairs=load_original(old,hashes)
    print('BASELINE VERIFIED: 11 core/adapter files, 2 experiment files, 30 complete pairs',flush=True)
    if a.check:return
    if a.execute is not None and a.execute!=30:parser.error('Replication requires the fixed 30-pair design')
    REPORTS.mkdir(mode=0o700,parents=True,exist_ok=True);p=REPORTS/(uuid.uuid4().hex+'.json')
    r={'revision':'28.8.2-leakage-validation','baseline_report':ORIGINAL,'baseline_sha256':digest(old),'source_sha256':hashes,'baseline_experiment_sha256':EXPECTED,'validation_sha256':{x.name:digest(x) for x in Path(__file__).parent.glob('*.py')},'platform':platform.platform(),'python':platform.python_version(),'seed':SEED,'finished':False,'failure':None,'planned_replication_pairs':a.execute or 0,'baseline':None,'replication_pairs':[],'replication':None,'scope':'Exploratory paired-block reanalysis; optional same-host fresh synthetic HTTP replication, fixed classifier thresholds; not an equivalence test, no timing mitigation, no LLM, Docker or real records.'}
    try:
        r['baseline']=summarize(pairs,original=True);save(p,r)
        if a.execute:
            rng=random.Random(SEED)
            for i in range(a.execute):
                r['replication_pairs'].append(base.pair(rng));save(p,r)
                if (i+1)%5==0:print(f'Verified {i+1}/{a.execute} fresh paired blocks',flush=True)
            r['replication']=summarize(r['replication_pairs'])
        r['finished']=True
    except BaseException as e:r['failure']=type(e).__name__;raise
    finally:save(p,r);print('Report:',p,flush=True)
    r.pop('replication_pairs');print(json.dumps(r,indent=2))
if __name__=='__main__':main()
