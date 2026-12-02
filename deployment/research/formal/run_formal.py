"""Run bounded model exploration, retain source hashes and concrete probe results."""
import argparse
import hashlib
import json
import os
import sys
import uuid
import unittest
import platform
from pathlib import Path
from model import run_models

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
OUT=Path.home()/'.opaqra-research'/'formal-model'
SOURCES=['opaqra_core/stage_registry.py','opaqra_core/stage_bound.py','opaqra_core/handoff.py','opaqra_core/proof.py','opaqra_core/key.py','opaqra_core/completion_receipt.py','services/stage_api.py','deployment/research/capability/admission.py','deployment/research/formal/model.py','deployment/research/formal/run_formal.py','deployment/research/formal/test_formal.py']

def main():
    p=argparse.ArgumentParser(); modes=p.add_mutually_exclusive_group(required=True); modes.add_argument('--execute',action='store_true'); modes.add_argument('--summary',action='store_true'); args=p.parse_args()
    if args.summary:
        latest=max(OUT.glob('*.json'),key=lambda x:x.stat().st_mtime_ns,default=None)
        if latest is None: raise SystemExit('No formal-model reports')
        print(latest.name); print(latest.read_text()); return
    import test_formal
    results=run_models()
    suite=unittest.defaultTestLoader.loadTestsFromModule(test_formal)
    tested=unittest.TextTestRunner(verbosity=2).run(suite)
    success=all(not results[n]['violations'] for n in ('workflow','quota','capability_prototype')) and tested.wasSuccessful()
    report={'revision':'28.6.1-bounded-model','finished':True,'passed':success,'python':platform.python_version(),'source_sha256':{s:hashlib.sha256((ROOT/s).read_bytes()).hexdigest() for s in SOURCES},'models':results,'concrete_and_model_tests':{'run':tested.testsRun,'failures':len(tested.failures),'errors':len(tested.errors),'skipped':len(tested.skipped)},'scope':'Finite abstractions, not implementation equivalence or liveness proof'}
    OUT.mkdir(mode=0o700,parents=True,exist_ok=True)
    path=OUT/(uuid.uuid4().hex+'.json')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f: json.dump(report,f,indent=2)
    print('Report:',path)
    print(json.dumps(report,indent=2))
    if not success: sys.exit(1)

if __name__=='__main__': main()
