"""Local foreground supervisor for the existing OPAQRA development deployment.
No workflow execution, key generation, builds, recreation, or database resets.
"""
import argparse
import fcntl
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / '.opaqra_lab' / 'launch'
STAGE = ['docker','compose','-p','opaqra-stage','-f','compose.stage.yml','-f','compose.agent-isolation.yml','-f','compose.mcp.yml']
LEGACY = ['docker','compose','-p','opaqra-distributed','-f','compose.distributed.yml']
STAGED_SERVICES = ('hr','payroll','notification','model-gateway')
LEGACY_SERVICES = ('hr','payroll','notification')
ROLES = {'monitor':8200,'execution':8300,'security':8400,'frontend':3000,'ollama':11434}

class LaunchError(RuntimeError): pass

def env_for_compose():
    env = os.environ.copy()
    env.update(OPAQRA_UID=str(os.getuid()), OPAQRA_GID=str(os.getgid()),
               OPAQRA_OLLAMA_VERSION=importlib.metadata.version('ollama'))
    return env

def port_open(port):
    try:
        with socket.create_connection(('127.0.0.1',port), timeout=.5): return True
    except OSError: return False

def get_json(port,path):
    # Ignore proxy environment and do not follow redirects.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(f'http://127.0.0.1:{port}{path}',timeout=3) as r:
        return json.load(r)

def model_ready():
    try:
        return any(m.get('name')=='qwen3:4b' or m.get('model')=='qwen3:4b'
                   for m in get_json(11434,'/api/tags')['models'])
    except (OSError,ValueError,KeyError,TypeError): return False

def preflight_ports(legacy, probe=port_open):
    names = ['monitor','frontend'] + (['execution','security'] if legacy else [])
    occupied = [f'{n}:{ROLES[n]}' for n in names if probe(ROLES[n])]
    if occupied: raise LaunchError('Existing listeners: '+', '.join(occupied)+'. Stop the matching OPAQRA Terminal processes yourself; no process was killed.')

def run(args, env, timeout=60):
    p = subprocess.run(args,cwd=ROOT,env=env,timeout=timeout,check=False,
                       stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    if p.returncode: raise LaunchError(f'{args[0]} {args[1]} failed (exit {p.returncode}); inspect the command locally.')
    return p.stdout

def existing_compose(compose, services, env):
    run(compose+['config','--quiet'],env)
    for service in services:
        ids=run(compose+['ps','-a','-q',service],env).split()
        if len(ids)!=1: raise LaunchError(f'{compose[3]}: expected one existing container for {service}; provision it using the earlier setup first.')
    # No creation, recreation, builds or changing networks.

def verify_inputs(legacy):
    files=['compose.stage.yml','compose.agent-isolation.yml','compose.mcp.yml',
           'monitoring/api.py','frontend/node_modules/next/dist/bin/next','frontend/package.json']
    if legacy: files += ['compose.distributed.yml','monitoring/collector.py','execution/api.py','security_lab/api.py','.opaqra_lab/operator_token']
    missing=[p for p in files if not (ROOT/p).is_file()]
    if missing: raise LaunchError('Missing required files: '+', '.join(missing))
    for tool in ('docker','node'):
        if not shutil.which(tool): raise LaunchError('Missing command: '+tool)

def wait_ready(name, predicate, children, seconds=60):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        for n,p in children.items():
            if p.poll() is not None: raise LaunchError(f'{n} exited; inspect its local log.')
        try:
            if predicate(): print(f'READY - {name}',flush=True); return
        except (OSError,ValueError,KeyError,TypeError): pass
        time.sleep(1)
    raise LaunchError(f'{name} readiness timed out; inspect local logs.')

class Supervisor:
    def __init__(self, env): self.env=env; self.children={}
    def spawn(self,name,args,cwd=ROOT,extra_env=None):
        log=LAB/f'{name}.log'
        fd=os.open(log,os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'ab') as out:
            os.fchmod(out.fileno(),0o600)
            self.children[name]=subprocess.Popen(args,cwd=cwd,env={**self.env,**(extra_env or {})},
                 stdout=out,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
        print(f'STARTED - {name} (log: {log.relative_to(ROOT)})',flush=True)
    def stop(self):
        # Only signal live processes created by this supervisor, never port owners.
        for name,p in reversed(list(self.children.items())):
            if p.poll() is None:
                try: os.killpg(p.pid,signal.SIGTERM)
                except ProcessLookupError: pass
        deadline=time.monotonic()+12
        for name,p in self.children.items():
            try: p.wait(timeout=max(0,deadline-time.monotonic()))
            except subprocess.TimeoutExpired:
                # Do not force-kill in-flight work.
                print(f'WARNING - {name} still stopping; inspect its Terminal/log.',flush=True)
        print('Host shutdown requested. Docker containers and pre-existing Ollama are left running.',flush=True)

def api_ready(port,path,key): return key in get_json(port,path)

def status():
    for name,port in ROLES.items(): print(f'{name:14} {port}: '+('listening (ownership not verified)' if port_open(port) else 'not listening'))
    for role,port in zip(LEGACY_SERVICES,(8111,8112,8113)):
        try: ok=get_json(port,'/').get('resource')==role.upper()+'_SERVICE'
        except (OSError,ValueError,TypeError): ok=False
        print(f'{role:14} {port}: '+('resource responded' if ok else 'not verified'))
    print('ollama qwen3:4b: '+('available' if model_ready() else 'not verified'))

def start(legacy):
    LAB.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(LAB/'supervisor.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise LaunchError('Another Launch supervisor owns the lock.')
        verify_inputs(legacy); preflight_ports(legacy)
        env=env_for_compose()
        run(['docker','info','--format','{{.ServerVersion}}'],env,timeout=20)
        existing_compose(STAGE,STAGED_SERVICES,env)
        if legacy: existing_compose(LEGACY,LEGACY_SERVICES,env)
        sup=Supervisor(env)
        try:
            if port_open(11434):
                if not model_ready(): raise LaunchError('Existing Ollama listener does not report qwen3:4b; inspect it locally.')
                print('REUSED - existing Ollama (not owned by Launch)',flush=True)
            else:
                ollama=shutil.which('ollama')
                if not ollama: raise LaunchError('Ollama command missing.')
                sup.spawn('ollama',[ollama,'serve'],extra_env={'OLLAMA_HOST':'127.0.0.1:11434'})
                wait_ready('Ollama qwen3:4b',model_ready,sup.children)
            run(STAGE+['start',*STAGED_SERVICES],env)
            for role,port in zip(LEGACY_SERVICES,(8111,8112,8113)):
                wait_ready(role,lambda r=role,p=port:get_json(p,'/').get('resource')==r.upper()+'_SERVICE',sup.children)
            # Gateway is internal; start + running status is not a functional inference test.
            ids=run(STAGE+['ps','--status','running','-q','model-gateway'],env).split()
            if len(ids)!=1: raise LaunchError('Model gateway not running.')
            print('RUNNING - model-gateway (no inference invoked)',flush=True)
            if legacy:
                run(LEGACY+['start',*LEGACY_SERVICES],env)
                wait_ready('legacy HR',lambda: isinstance(get_json(8101,'/'),dict),sup.children)
                sup.spawn('collector',[sys.executable,'-u','monitoring/collector.py'])
                for name,module in [('execution','execution.api:app'),('security','security_lab.api:app')]:
                    sup.spawn(name,[sys.executable,'-m','uvicorn',module,'--host','127.0.0.1','--port',str(ROLES[name])])
                    wait_ready(name,lambda n=name:api_ready(ROLES[n],'/openapi.json','openapi'),sup.children)
            sup.spawn('monitor',[sys.executable,'-m','uvicorn','monitoring.api:app','--host','127.0.0.1','--port','8200'])
            for path,key in [('/api/stages','summary'),('/api/bound','resources'),('/api/recover','complete_snapshot'),('/api/ledger','status'),('/api/benchmark','performance')]:
                wait_ready(path,lambda p=path,k=key:api_ready(8200,p,k),sup.children)
            sup.spawn('frontend',[shutil.which('node'),'node_modules/next/dist/bin/next','dev','--hostname','127.0.0.1','--port','3000'],cwd=ROOT/'frontend')
            wait_ready('Lens',lambda:api_ready(3000,'/api/benchmark','performance'),sup.children,90)
            print('OPAQRA LAUNCH READY - http://127.0.0.1:3000\nCtrl+C requests shutdown of Launch-owned host processes. Finish all operations first.',flush=True)
            while True:
                for name,p in sup.children.items():
                    if p.poll() is not None: raise LaunchError(f'{name} exited; inspect its local log. No auto-restart.')
                time.sleep(2)
        finally: sup.stop()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['start','status','logs'])
    parser.add_argument('--legacy',action='store_true',help='Also start existing legacy execution/security deployment and collector')
    parser.add_argument('--service',choices=tuple(ROLES)+('collector',),default='monitor')
    args=parser.parse_args()
    try:
        if args.command=='status': status()
        elif args.command=='logs':
            path=LAB/f'{args.service}.log'
            if not path.is_file(): raise LaunchError('Log not found.')
            with path.open('rb') as f:
                f.seek(max(0,path.stat().st_size-32768)); print(f.read().decode(errors='replace'))
        else: start(args.legacy)
        return 0
    except KeyboardInterrupt: return 130
    except (LaunchError,OSError,subprocess.TimeoutExpired,importlib.metadata.PackageNotFoundError) as e:
        print(f'LAUNCH HALTED: {e}',file=sys.stderr); return 1

if __name__=='__main__': raise SystemExit(main())
