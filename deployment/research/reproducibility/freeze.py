"""Freeze selected source and evidence locally. Never writes to either worktree."""
import argparse, hashlib, importlib.metadata as md, io, json, os, platform
from pathlib import Path, PurePosixPath
import stat, subprocess, sys, uuid, zipfile

HERE = Path(__file__).resolve().parent
RELEASE = 'ea053c9324e50651940496afe7af33a3f542371d'
TAG = 'v1.0.0-rc.1'
BASELINE = 'inference-leakage/d76b27208eff4c3087c862e9fbf525f2.json'
VALIDATION = 'leakage-validation/bad55c6f9f4c4287a138e3f48b4786a9.json'
EVIDENCE = [
 ('original','deployment/benchmark/comparative-results/f3f0a9f7d2744b6fbd32e23eb7fd6a4f.jsonl'),
 ('original','deployment/benchmark/matched-results/4ef27117113b4cf6b47157647238937f.jsonl'),
 ('reports','reference-ablation/508a5a218f40441d8fd6d9ad5b02f0cb.jsonl'),
 ('reports','auth-ablation/42b11086217444d19eee0a4487f9aa28.json'),
 ('reports','core-module/dd173fab941547ccbe6faf3a8724508a.json'),
 ('reports','v2-integration/opaqra-v2-aceee232cbee.json'),
 ('reports','formal-model/0917d776b05f42329003a1a5b8dfb85f.json'),
 ('reports','distributed-recovery/opaqra-recovery-87bde32df45c.json'),
 ('reports','recovery-model/044871b160074274a5ddca8acfe50c5d.json'),
 ('reports','multi-workload/b56f013e998149ae82e5625df41a11bb.json'),
 ('reports','distributed-workloads/opaqra-mw-88966b0eadca.json'),
 ('reports',BASELINE),('reports',VALIDATION),
]
OPTIONAL = [('original','deployment/benchmark/comparative-results/'+x+'.jsonl') for x in (
 '5613c04a02a94cf9986f0931839bb405','0321a62d71da47d9b00e6f9779d5ded5','38c6ce9df57143c3b64650321c4eb893','9275c0d7dafb4f1bb3fecc8eb6a6f770','e56fe8d059ca42349d337cd3058a3e52')]
SELF = ['freeze.py','test_freeze.py','inventory.json','README.md']

def sha(data): return hashlib.sha256(data).hexdigest()
def git(root,*args):
 return subprocess.check_output(['git','-C',str(root),*args], env={**os.environ,'GIT_OPTIONAL_LOCKS':'0'})
def safe_name(name,source=False):
 p=PurePosixPath(name)
 if not name or p.is_absolute() or str(p)!=name or '..' in p.parts or '\\' in name: raise ValueError('unsafe path: '+name)
 if source:
  for part in p.parts:
   s=part.lower()
   if s in {'.git','.opaqra_lab','node_modules','.next','__pycache__','flow-keys','flow-data','operator_token'} or s.startswith(('.env','.venv')) or s.endswith(('.pem','.key','.p12','.pfx','.db','.sqlite','.sqlite3','.db-wal','.db-shm','.log','.zip','.jsonl')):
    raise ValueError('runtime/secret path in source: '+name)
  if 'ticket' in p.name.lower() and p.suffix=='.json': raise ValueError('ticket in source: '+name)
 return p

def read(root,name,source=False):
 p=safe_name(name,source); path=root
 for part in p.parts:
  path=path/part
  if path.is_symlink(): raise ValueError('symlink: '+str(path))
 if not path.is_file(): raise FileNotFoundError(str(path))
 return path.read_bytes()

def zip_sources(root,names):
 buf=io.BytesIO()
 with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
  for name in sorted(set(names)):
   data=read(root,name,True)
   z.writestr(name,data)
 return buf.getvalue()

def zip_manifest(data):
 with zipfile.ZipFile(io.BytesIO(data)) as z:
  if z.testzip(): raise ValueError('bad archive')
  out={}
  for i in z.infolist():
   if i.is_dir(): continue
   safe_name(i.filename,True)
   if stat.S_ISLNK(i.external_attr>>16) or i.filename in out: raise ValueError('invalid archive entry')
   out[i.filename]=sha(z.read(i))
 return out

def verify_hashes(sources,expected):
 for name,h in expected.items():
  if sources.get(name)!=h: raise ValueError('source hash mismatch: '+name)

def validate_reports(raw,source):
 b=raw[('reports',BASELINE)]; v=json.loads(raw[('reports',VALIDATION)])
 if v.get('revision')!='28.8.2-leakage-validation' or v.get('finished') is not True or v.get('failure') is not None: raise ValueError('invalid validation report')
 if v.get('baseline_report')!=PurePosixPath(BASELINE).name or v.get('baseline_sha256')!=sha(b): raise ValueError('baseline report digest mismatch')
 verify_hashes(source,v['source_sha256'])
 verify_hashes(source,{'deployment/research/inference_leakage/'+k:h for k,h in v['baseline_experiment_sha256'].items()})
 verify_hashes(source,{'deployment/research/leakage_validation/'+k:h for k,h in v['validation_sha256'].items()})
 return {'latest_source_hashes_verified':len(v['source_sha256'])+len(v['baseline_experiment_sha256'])+len(v['validation_sha256']), 'baseline_report_sha256':sha(b)}

def collect(original,hardening,reports):
 roots={'original':original,'hardening':hardening,'reports':reports}
 for r in (original,hardening):
  if git(r,'rev-parse',TAG+'^{}').decode().strip()!=RELEASE: raise ValueError('RC1 tag mismatch: '+str(r))
  if Path(git(r,'rev-parse','--show-toplevel').decode().strip()).resolve()!=r: raise ValueError('not expected worktree root')
 if original==hardening: raise ValueError('worktrees must differ')
 base=git(original,'archive','--format=zip',RELEASE); base_hash=zip_manifest(base)
 inv=json.loads((HERE/'inventory.json').read_text())
 own=[str(HERE.relative_to(hardening)/x) for x in SELF]
 # Explicit original experiment files; all other paths are from the verified release tree.
 sources={'rc1.zip':base,'original-source.zip':zip_sources(original,list(base_hash)+inv['original']), 'hardening-source.zip':zip_sources(hardening,list(base_hash)+inv['hardening']+own)}
 source_hashes={k:zip_manifest(v) for k,v in sources.items()}
 raw={}; absent=[]
 for group,name in EVIDENCE+OPTIONAL:
  try: raw[(group,name)]=read(roots[group],name)
  except FileNotFoundError:
   if (group,name) in EVIDENCE: absent.append(group+':'+name)
 if absent: raise ValueError('Required reports missing (no files written):\n'+'\n'.join(absent))
 provenance=validate_reports(raw,source_hashes['hardening-source.zip'])
 # Historical reports are retained unchanged, not asserted to match the latest tree.
 meta={'revision':'28.9.1-research-freeze','release_commit':RELEASE,'source_hashes':source_hashes,'provenance':provenance,'worktrees':{g:{'head':git(roots[g],'rev-parse','HEAD').decode().strip(),'branch':git(roots[g],'rev-parse','--abbrev-ref','HEAD').decode().strip(),'status':git(roots[g],'status','--short','--untracked-files=normal').decode()} for g in ('original','hardening')},'environment':{'platform':platform.platform(),'python':platform.python_version(),'packages':sorted((d.metadata.get('Name',''),d.version) for d in md.distributions())},'optional_reports_missing':[g+':'+n for g,n in OPTIONAL if (g,n) not in raw], 'scope':'Private local preservation only; latest leakage source hashes checked; historical source equivalence and clean external reproduction not established.'}
 files={'source/'+k:v for k,v in sources.items()}
 files.update({'evidence/'+g+'/'+n:v for (g,n),v in raw.items()})
 meta['files']={k:{'sha256':sha(v),'bytes':len(v)} for k,v in files.items()}
 return files,meta

def write_bundle(out,files,meta):
 out.mkdir(mode=0o700,parents=True,exist_ok=False)
 for name,data in files.items():
  p=out/safe_name(name); p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
  with p.open('xb') as f: os.chmod(p,0o600); f.write(data)
 p=out/'manifest.json'
 with p.open('x') as f: os.chmod(p,0o600); json.dump(meta,f,indent=2);f.write('\n')
 verify_bundle(out)

def verify_bundle(out):
 meta=json.loads(read(out,'manifest.json'))
 for name,record in meta['files'].items():
  data=read(out,name)
  if len(data)!=record['bytes'] or sha(data)!=record['sha256']: raise ValueError('bundle integrity mismatch: '+name)
  if name.startswith('source/'): verify_hashes(zip_manifest(data),meta['source_hashes'][PurePosixPath(name).name])
 return len(meta['files'])

def main():
 p=argparse.ArgumentParser(); modes=p.add_mutually_exclusive_group(required=True)
 modes.add_argument('--check',action='store_true');modes.add_argument('--execute',action='store_true');modes.add_argument('--verify',type=Path)
 a=p.parse_args()
 if a.verify: print('BUNDLE VERIFIED:',verify_bundle(a.verify.resolve()),'files');return
 home=Path.home();hardening=HERE.parents[2].resolve();original=(home/'Desktop/OPAQRA').resolve();reports=home/'.opaqra-research'
 files,meta=collect(original,hardening,reports)
 print('FREEZE PREFLIGHT PASSED:',len(meta['source_hashes']['hardening-source.zip']),'hardening source files;',len(files)-3,'evidence files;',meta['provenance']['latest_source_hashes_verified'],'latest source hashes verified')
 if meta['optional_reports_missing']: print('Optional reports absent:',meta['optional_reports_missing'])
 if a.execute:
  out=reports/'reproducibility'/('freeze-'+uuid.uuid4().hex)
  write_bundle(out,files,meta);print('BUNDLE VERIFIED:',len(files),'files');print('Private bundle:',out)
if __name__=='__main__':
 try:main()
 except Exception as e:sys.exit('FREEZE FAILED: '+str(e))
