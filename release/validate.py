"""Validate preserved source and nine selected component suites."""
import argparse, hashlib, json, os, platform, re, sqlite3, subprocess, sys, tempfile
from pathlib import Path
from importlib.metadata import version, PackageNotFoundError
ROOT=Path(__file__).resolve().parents[1]
SUITES={'atomic_handoff/test_receiver.py':13,'reference_delivery/test_recovery.py':15,'distributed_recovery/test_distributed_recovery.py':10,'recovery_model/test_model.py':8,'multi_workload/test_workloads.py':10,'distributed_workloads/test_distributed.py':8,'inference_leakage/test_leakage.py':6,'leakage_validation/test_validation.py':8,'recovery_comparison/test_comparison.py':8}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify():
    m=json.loads((ROOT/'release/source-provenance.json').read_text())
    if len(m['original_files'])!=227:raise ValueError('unexpected source inventory')
    for n,e in m['original_files'].items():
        f=ROOT/e['path']
        if not f.is_file() or f.is_symlink() or sha(f)!=e['sha256']:raise ValueError('source mismatch: '+n)
    for line in (ROOT/'release/SHA256SUMS.txt').read_text().splitlines():
        h,n=line.split('  ',1); f=ROOT/n
        if not f.is_file() or f.is_symlink() or sha(f)!=h:raise ValueError('release mismatch: '+n)
    print('SOURCE PROVENANCE VERIFIED: 227 original files',flush=True); return m

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--verify-only',action='store_true'); p.add_argument('--development',action='store_true',help='different dependency versions, smoke test only'); p.add_argument('--output',type=Path); a=p.parse_args(); m=verify()
    if a.verify_only:return
    if not a.output:p.error('--output required')
    out=a.output.resolve()
    if ROOT==out or ROOT in out.parents or out.exists():p.error('new output outside source tree required')
    pins=dict(l.split('==') for l in (ROOT/'release/requirements-component-tests.txt').read_text().splitlines() if l and not l.startswith('#')); versions={}
    for n,v in pins.items():
        try:versions[n]=version(n)
        except PackageNotFoundError:versions[n]=None
        if not a.development and versions[n]!=v:raise ValueError(f'{n}: expected {v}, got {versions[n]}')
    if not a.development:
        if sys.prefix==sys.base_prefix or not re.search(r'^include-system-site-packages\s*=\s*false\s*$',(Path(sys.prefix)/'pyvenv.cfg').read_text().lower(),re.M):raise ValueError('use a fresh isolated venv')
        if platform.python_version()!='3.14.6':raise ValueError('strict mode requires Python 3.14.6')
        subprocess.run([sys.executable,'-I','-m','pip','check'],check=True);print('PINNED COMPONENT DEPENDENCIES VERIFIED',flush=True)
    results={}
    for suite,expected in SUITES.items():
        with tempfile.TemporaryDirectory(prefix='opaqra-release-test-') as h:
            env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME','PYTHONSTARTUP') and not k.startswith('OPAQRA_')};env.update(HOME=h,TMPDIR=h,XDG_CACHE_HOME=h,PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1')
            try:
                r=subprocess.run([sys.executable,'-B',str(ROOT/'deployment/research'/suite)],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
            except subprocess.TimeoutExpired as exc:
                r=subprocess.CompletedProcess(exc.cmd,124,exc.stdout or b'')
                print('SUITE TIMEOUT: '+suite,flush=True)
            t=r.stdout.decode(errors='replace'); match=re.search(r'^Ran (\d+) tests? in ',t,re.M); ran=int(match.group(1)) if match else 0; passed=r.returncode==0 and ran==expected and bool(re.search(r'^OK\s*$',t,re.M))
            results[suite]={'ran':ran,'expected':expected,'exit_code':r.returncode,'passed':passed,'output_sha256':hashlib.sha256(r.stdout).hexdigest()};print(f'{suite}: {ran}/{expected} '+('PASS' if passed else 'FAIL'),flush=True)
            if not passed:print(t,flush=True)
    verify(); passed=all(x['passed'] for x in results.values()); report={'scope':'Selected offline component regression, not full deployment or recorded-data reanalysis','mode':'development-smoke' if a.development else 'strict-pinned','source_archive_sha256':m['source_archive_sha256'],'release_inventory_sha256':sha(ROOT/'release/SHA256SUMS.txt'),'python':platform.python_version(),'platform':platform.platform(),'sqlite':sqlite3.sqlite_version,'packages':versions,'suites':results,'tests_ran':sum(x['ran'] for x in results.values()),'passed':passed}
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('x') as f:json.dump(report,f,indent=2);f.write('\n')
    print(f'COMPONENT REGRESSION: {report["tests_ran"]}/{sum(SUITES.values())} '+('PASS' if passed else 'FAIL'))
    if not passed:sys.exit(1)
if __name__=='__main__':main()
