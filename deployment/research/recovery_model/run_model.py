"""Read-only source guard, finite exploration, actual module regression suites."""
import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import uuid
from pathlib import Path
import model

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
OUT=Path.home()/'.opaqra-research'/'recovery-model'
SUITES=[('model','deployment/research/recovery_model/test_model.py',8),('atomic_receiver','deployment/research/atomic_handoff/test_receiver.py',13),('reference_rotation','deployment/research/reference_delivery/test_recovery.py',15),('distributed_recovery','deployment/research/distributed_recovery/test_distributed_recovery.py',10)]


def hashes():
    manifest=json.loads((HERE/'source_manifest.json').read_text())
    actual={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in manifest}
    mismatch=[p for p in manifest if actual[p]!=manifest[p]]
    if mismatch:raise SystemExit('Source mismatch: '+', '.join(mismatch))
    sys.path.insert(0,str(ROOT))
    from deployment.research.distributed_recovery.adapter import render_api
    rendered=hashlib.sha256(render_api((ROOT/'services/stage_api.py').read_text()).encode()).hexdigest()
    if rendered!='69886e1e2bc4aaf5d5380acfeeaaf08b5c638da479c22b3b975f0d4faf637e74':raise SystemExit('Rendered API does not match live report')
    extra=[p for _,p,_ in SUITES]+[str((HERE/f).relative_to(ROOT)) for f in ['model.py','run_model.py','source_manifest.json']]
    actual.update({p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in extra})
    return actual,rendered


def main():
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True);g.add_argument('--check',action='store_true');g.add_argument('--execute',action='store_true');g.add_argument('--summary',action='store_true');a=p.parse_args()
    if a.summary:
        latest=max(OUT.glob('*.json'),key=lambda f:f.stat().st_mtime_ns,default=None)
        if latest is None:raise SystemExit('No recovery-model report')
        print(latest.name);print(latest.read_text());return 0
    source,rendered=hashes();print('RECOVERY MODEL SOURCE VERIFIED: 11 live-report source hashes and rendered API match',flush=True)
    if a.check:return 0
    result=model.run_models();normal=result['normal'];mutants=result['negative_controls']
    passed=not normal['violations'] and set(normal['witnesses'])==set(model.WITNESSES) and all(inv in mutants[m]['violations'] for m,inv in model.MUTATIONS.items())
    report={'revision':'28.6.5-recovery-model','finished':False,'passed':False,'python':platform.python_version(),'source_sha256':source,'rendered_api_sha256':rendered,'models':result,'suites':{},'failure':None,'scope':'One workflow; fixed valid scope and trusted keys/storage; two Payroll rotations maximum; abstract expiry; HR-to-Payroll coordinator only; not a liveness or implementation-equivalence proof.'}
    try:
        for name,path,n in SUITES:
            proc=subprocess.run([sys.executable,'-B',str(ROOT/path)],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
            match=re.search(r'Ran (\d+) tests?',proc.stdout)
            count=int(match.group(1)) if match else 0
            ok=proc.returncode==0 and count==n and bool(re.search(r'^OK\s*$',proc.stdout,re.M))
            report['suites'][name]={'expected':n,'run':count,'passed':ok,'exit_code':proc.returncode}
            print(f'{name}: {count}/{n} tests, '+('PASS' if ok else 'FAIL'),flush=True)
            if not ok:
                passed=False
                # Local diagnostics only; do not include captured output in JSON.
                print(proc.stdout,file=sys.stderr)
        report['finished']=True;report['passed']=passed
    except (Exception,KeyboardInterrupt) as exc:report['failure']=type(exc).__name__
    OUT.mkdir(mode=0o700,parents=True,exist_ok=True)
    path=OUT/(uuid.uuid4().hex+'.json')
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:json.dump(report,f,indent=2);f.write('\n')
    print('Report:',path);print(json.dumps(report,indent=2));return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
