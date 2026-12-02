"""Fresh macOS/Docker Desktop research deployment. Never migrate or reset existing state."""
import argparse
import fcntl
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
ROLES = ('hr', 'payroll', 'notification')
STAGE = ['docker','compose','-p','opaqra-stage','-f','compose.stage.yml','-f','compose.agent-isolation.yml','-f','compose.mcp.yml']
LEGACY = ['docker','compose','-p','opaqra-distributed','-f','compose.distributed.yml']
BASE = ('Dockerfile.distributed','opaqra_core/__init__.py','opaqra_core/handoff.py','opaqra_core/proof.py','opaqra_core/workflow_reference.py','services/distributed_worker.py','services/distributed_api.py','services/secure_distributed_api.py')
STAGED = ('Dockerfile.stage','opaqra_core/stage_registry.py','opaqra_core/stage_bound.py','opaqra_core/trace.py','opaqra_core/trace_middleware.py','opaqra_core/completion_receipt.py','services/stage_api.py')
GATEWAY = ('deployment/isolated-agent/Dockerfile.gateway','deployment/isolated-agent/model_gateway.py')
AGENT = ('deployment/isolated-agent/Dockerfile.agent','agents/staged_agent.py','deployment/isolated-agent/staged_client.py','deployment/isolated-agent/check_isolation.py')
MCP = tuple('deployment/mcp/'+x for x in ('Dockerfile','controller.py','mcp_server.py','test_mcp.py','test_controller.py'))
IMAGES = ('opaqra-distributed:local','opaqra-stage:local','opaqra-model-gateway:local','opaqra-isolated-agent:local','opaqra-mcp:local')
SOURCES = set(BASE+STAGED+GATEWAY+AGENT+MCP+('services/create_database.py','services/create_agent_identity.py','deployment/provision_flow_keys.py','deployment/split_resources.py','deployment/ledger/ledger.py','deployment/ledger/trust.py','deployment/launch/launch.py','monitoring/recover_ledger_monitor.py','monitoring/api.py','frontend/package.json','frontend/package-lock.json','start.sh','compose.stage.yml','compose.agent-isolation.yml','compose.mcp.yml','compose.distributed.yml','deployment/setup/requirements-host.txt'))
RUNTIME = ('.opaqra_lab','datasets/enterprise.db','deployment/flow-keys','deployment/flow-data','deployment/stage-state','deployment/flow-state','deployment/telemetry','.venv','.venv-mcp','frontend/node_modules')
class SetupError(RuntimeError): pass

def exists(path): return path.exists() or path.is_symlink()

def ensure_source(root, legacy=False):
    required = SOURCES | ({'execution/api.py','security_lab/api.py','monitoring/collector.py'} if legacy else set())
    missing = sorted(p for p in required if not (root/p).is_file() or (root/p).is_symlink())
    if missing: raise SetupError('Missing or symlinked source: '+', '.join(missing))
    for name in ('deployment','services','datasets','frontend','opaqra_core','agents'):
        if (root/name).is_symlink(): raise SetupError('Symlinked project directory: '+name)
    # Require portable trust rather than a developer-specific hardcoded pin.
    if 'trust.read_pin' not in (root/'monitoring/recover_ledger_monitor.py').read_text():
        raise SetupError('Install portable Ledger update first.')

def existing_runtime(root): return [p for p in RUNTIME if exists(root/p)]

def require_fresh(root):
    present=existing_runtime(root)
    if present: raise SetupError('Existing environment; no setup changes made: '+', '.join(present))

def run(args, root=ROOT, env=None, capture=False):
    p=subprocess.run([str(x) for x in args],cwd=root,env=env,check=True,text=True,stdout=subprocess.PIPE if capture else None)
    return p.stdout.strip() if capture else None

def create_exclusive(path, data, mode=0o600):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,'wb') as f:
        f.write(data); f.flush(); os.fsync(f.fileno())

def provision(root, python, legacy=False):
    # This helper is called only after the full fresh-environment preflight.
    for p in RUNTIME[:7]:
        if exists(root/p): raise SetupError('Runtime already exists: '+p)
    (root/'datasets').mkdir(mode=0o700,exist_ok=True)
    run([python,'services/create_database.py'],root)
    (root/'datasets/enterprise.db').chmod(0o600)
    run([python,'services/create_agent_identity.py'],root)
    run([python,'deployment/provision_flow_keys.py'],root)
    create_exclusive(root/'deployment/flow-keys/public/agent_signing.pem',(root/'.opaqra_lab/agent_public.pem').read_bytes(),0o644)
    run([python,'deployment/split_resources.py'],root)
    for name in ('stage-state','flow-state') if legacy else ('stage-state',):
        for role in ROLES: (root/'deployment'/name/role).mkdir(mode=0o700,parents=True)
    if legacy:
        create_exclusive(root/'.opaqra_lab/operator_token',(secrets.token_hex(32)+'\n').encode())
        (root/'deployment/telemetry').mkdir(mode=0o700)
    run([python,'-m','deployment.ledger.ledger','init'],root)

def build_context(root, target, names, flatten=False):
    for name in names:
        source=root/name
        if source.is_symlink() or not source.is_file(): raise SetupError('Invalid build source: '+name)
        dest=target/(source.name if flatten else name)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,dest)

def build_images(root, env):
    # Explicit allowlists keep secrets, virtualenvs, databases and backups out of build contexts.
    for image, files, dockerfile, flatten, extra in (
        (IMAGES[0],BASE,'Dockerfile.distributed',False,[]),
        (IMAGES[1],STAGED,'Dockerfile.stage',False,[]),
        (IMAGES[2],GATEWAY,'deployment/isolated-agent/Dockerfile.gateway',False,[]),
        (IMAGES[3],AGENT,'deployment/isolated-agent/Dockerfile.agent',False,['--build-arg','OLLAMA_VERSION='+env['OPAQRA_OLLAMA_VERSION']]),
        (IMAGES[4],MCP,'Dockerfile',True,[])):
        with tempfile.TemporaryDirectory(prefix='opaqra-build-') as d:
            build_context(root,Path(d),files,flatten)
            run(['docker','build','-t',image,'-f',str(Path(d)/dockerfile),*extra,d],root,env)

def port_open(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=.4): return True
    except OSError: return False

def docker_preflight(root, env, legacy):
    if env.get('DOCKER_HOST') or env.get('DOCKER_CONTEXT'):
        raise SetupError('Unset DOCKER_HOST and DOCKER_CONTEXT; select a local dedicated Docker context explicitly.')
    endpoint=run(['docker','context','inspect','--format','{{.Endpoints.docker.Host}}'],root,env,True)
    if not endpoint.startswith('unix://'): raise SetupError('Only a local Unix-socket Docker endpoint is supported.')
    run(['docker','info','--format','{{.ServerVersion}}'],root,env,True)
    for project in ('opaqra-stage','opaqra-distributed'):
        if run(['docker','ps','-aq','--filter','label=com.docker.compose.project='+project],root,env,True):
            raise SetupError('Existing Docker project: '+project)
    tags=set(run(['docker','image','ls','--format','{{.Repository}}:{{.Tag}}'],root,env,True).splitlines())
    if tags.intersection(IMAGES): raise SetupError('Existing OPAQRA image tags; use a separate clean Docker environment.')
    ports=[3000,8200,8111,8112,8113]+([8101,8300,8400] if legacy else [])
    busy=[str(p) for p in ports if port_open(p)]
    if busy: raise SetupError('Ports occupied: '+', '.join(busy))
    run(STAGE+['config','--quiet'],root,env)
    if legacy: run(LEGACY+['config','--quiet'],root,env)

def setup(root, legacy=False):
    ensure_source(root,legacy); require_fresh(root)
    if sys.version_info < (3,12): raise SetupError('Use Python 3.12+; the reference host is 3.14.6.')
    if os.getuid()==0: raise SetupError('Do not run setup with sudo/root.')
    for name in ('docker','node','npm','ollama'):
        if not shutil.which(name): raise SetupError('Missing command: '+name)
    env={**os.environ,'OPAQRA_UID':str(os.getuid()),'OPAQRA_GID':str(os.getgid()),'OPAQRA_OLLAMA_VERSION':'0.6.3'}
    docker_preflight(root,env,legacy)
    # Model download is a separate explicit operator action.
    models=run(['ollama','list'],root,env,True)
    if not any(line.split() and line.split()[0]=='qwen3:4b' for line in models.splitlines()):
        raise SetupError('Run ollama serve (if needed) and ollama pull qwen3:4b first.')
    os.umask(0o077)
    run([sys.executable,'-m','venv','.venv'],root)
    python=root/'.venv/bin/python'
    run([python,'-m','pip','install','-r','deployment/setup/requirements-host.txt'],root)
    run([python,'-m','pip','check'],root)
    run(['npm','ci'],root/'frontend',env)
    run(['node','node_modules/typescript/bin/tsc','--noEmit'],root/'frontend',env)
    provision(root,python,legacy)
    build_images(root,env)
    run(STAGE+['up','--no-start','--no-build','--pull','never','hr','payroll','notification','model-gateway'],root,env)
    if legacy: run(LEGACY+['up','--no-start','--no-build','--pull','never',*ROLES],root,env)
    print('SETUP COMPLETE — containers created, not started; no workflows or tickets issued.')
    print('Next: ./start.sh'+(' --legacy' if legacy else ''))
    print('Ledger identity created; initial checkpoint enrollment is a separate operator action.')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    actions=p.add_mutually_exclusive_group(required=True)
    actions.add_argument('--check',action='store_true',help='Read-only source and existing-runtime inspection')
    actions.add_argument('--execute',action='store_true',help='Provision a new isolated installation only')
    p.add_argument('--legacy',action='store_true')
    a=p.parse_args()
    try:
        ensure_source(ROOT,a.legacy)
        if a.check:
            print('SOURCE CHECK PASSED')
            present=existing_runtime(ROOT)
            print('Existing runtime (not modified): '+(', '.join(present) if present else 'none detected'))
            print('Mode: '+('legacy + staged' if a.legacy else 'staged only'))
            print('No package installation, Docker calls or writes performed.')
            return 0
        # Serialize setup invocations without creating runtime state during check.
        fd=os.open(ROOT/'deployment/setup/.setup.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'w') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            setup(ROOT,a.legacy)
        return 0
    except (SetupError,OSError,subprocess.SubprocessError) as e:
        print('SETUP HALTED: '+str(e),file=sys.stderr)
        print('No automatic retry or cleanup. Preserve existing files; inspect any partial fresh setup.',file=sys.stderr)
        return 1
if __name__=='__main__': sys.exit(main())
