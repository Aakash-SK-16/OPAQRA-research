"""Read-only projection of local synthetic benchmark reports; never executes trials."""
import json, math, re, statistics
from pathlib import Path
from datetime import datetime, timezone
from fastapi import APIRouter
from fastapi.responses import JSONResponse
ROOT=Path(__file__).resolve().parents[1]
router=APIRouter()
SOURCES={'performance':('results','OPAQRA-LIVE-BENCHMARK-V1'),'confidentiality':('confidentiality-results','OPAQRA-CONFIDENTIALITY-V1'),'adversarial':('adversarial-results','OPAQRA-ADVERSARIAL-V1'),'recovery':('recovery-results','OPAQRA-RECOVERY-BENCHMARK-V1')}
STAGES=('start','hr','payroll','notification')
ARCH=('raw_record_baseline','least_privilege_baseline','opaqra_live')

def number(v):
    if type(v) not in (int,float) or not math.isfinite(v) or v<0: raise ValueError('invalid measurement')
    return v

def count(v):
    if type(v) is not int or not 0<=v<=1000000000: raise ValueError('invalid count')
    return v

def stats(values):
    if not values: return None
    a=sorted(values); return dict(n=len(a),min_ms=a[0],median_ms=round(statistics.median(a),3),p95_ms=a[math.ceil(.95*len(a))-1],max_ms=a[-1])

def project(kind,r):
    outcome=r['outcome']
    if outcome not in ('COMPLETED','INCOMPLETE','BASELINES_ONLY') or (outcome=='BASELINES_ONLY' and kind!='confidentiality'): raise ValueError('outcome')
    d={'outcome':outcome}
    if kind=='recovery':
        if r['case'] not in ('receipt','handoff'): raise ValueError('case')
        d['case']=r['case']
    if outcome!='COMPLETED': return d
    if kind=='performance':
        if r['mode']!='host_signed_http_no_ai' or r['unique_references']!=3: raise ValueError('mode')
        calls=r['calls']
        if [c['stage'] for c in calls]!=list(STAGES) or not all(c['http_status']==200 and c['allowlist_passed'] is True for c in calls): raise ValueError('calls')
        d.update(workflow_ms=number(r['workflow_ms']),stages={c['stage']:number(c['latency_ms']) for c in calls},response_bytes=count(r['total_response_bytes']))
    elif kind=='confidentiality':
        d['architectures']={k:{f:count(r['architectures'][k][f]) for f in ('sensitive_field_occurrences','canonical_response_bytes','tool_responses','pending_notifications')} for k in ARCH}
    elif kind=='adversarial':
        d['checks']={k:{f:count(r['summary'][k][f]) for f in ('attempted','passed')} for k in ('negative','positive')}
        if any(x['passed']>x['attempted'] for x in d['checks'].values()): raise ValueError('checks')
    elif kind=='recovery':
        if r['exactly_one_admission_per_resource'] is not True or r['pending_notifications']!=2: raise ValueError('effects')
        d.update(total_test_ms=number(r['total_test_ms']),recovery_interval_ms=number(r['recovery_interval_ms']))
    return d

def collect(root=ROOT):
    result={}; history=[]; unreadable=0
    for kind,(folder,schema) in SOURCES.items():
        directory=root/'deployment/benchmark'/folder
        paths=list(directory.glob('*.json'))
        if len(paths)>500: raise ValueError('report limit exceeded')
        rows=[]; bad=0
        for p in paths:
            try:
                if p.is_symlink() or not re.fullmatch(r'[a-f0-9]{32}\.json',p.name) or p.stat().st_size>262144: raise ValueError('file')
                with p.open('rb') as f: r=json.loads(f.read(262145))
                if r['schema']!=schema or r['run_id']!=p.stem: raise ValueError('schema')
                row=project(kind,r); row['report_id']=p.stem; row['file_modified_epoch']=number(p.stat().st_mtime); rows.append(row)
            except (OSError,ValueError,TypeError,KeyError,OverflowError,AttributeError): bad+=1
        rows.sort(key=lambda r:(r['file_modified_epoch'],r['report_id']))
        ok=[r for r in rows if r['outcome']=='COMPLETED']
        out=dict(recorded=len(rows),completed=len(ok),incomplete=sum(r['outcome']=='INCOMPLETE' for r in rows),baselines_only=sum(r['outcome']=='BASELINES_ONLY' for r in rows),unreadable=bad)
        if kind=='performance':
            out.update(workflow=stats([r['workflow_ms'] for r in ok]),stages={s:stats([r['stages'][s] for r in ok]) for s in STAGES},samples=[{k:r[k] for k in ('report_id','workflow_ms','response_bytes')} for r in ok])
        elif kind in ('confidentiality','adversarial'): out['latest_completed']=ok[-1] if ok else None
        else:
            out['cases']={case:dict(recorded=sum(r['case']==case for r in rows),completed=sum(r['case']==case for r in ok),recovery=stats([r['recovery_interval_ms'] for r in ok if r['case']==case]),total=stats([r['total_test_ms'] for r in ok if r['case']==case])) for case in ('receipt','handoff')}
        result[kind]=out; unreadable+=bad
        history.extend(dict(category=kind,**{k:r[k] for k in ('report_id','outcome','file_modified_epoch')}) for r in rows)
    return dict(timestamp=datetime.now(timezone.utc).isoformat(),complete_report_scan=unreadable==0,unreadable=unreadable,**result,history=sorted(history,key=lambda r:r['file_modified_epoch'],reverse=True)[:100])

@router.get('/api/benchmark')
def benchmark():
    try: return JSONResponse(collect(),headers={'Cache-Control':'no-store'})
    except (OSError,ValueError,TypeError,OverflowError): return JSONResponse({'error':'Benchmark report scan unavailable'},status_code=503)
