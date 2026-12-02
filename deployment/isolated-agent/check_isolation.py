"""Read-only checks; no tickets consumed and no business operations executed."""
import os
from pathlib import Path
import requests

session = requests.Session()
session.trust_env = False
failed = []

def check(name, ok):
    print(('PASS' if ok else 'FAIL') + ' - ' + name)
    if not ok:
        failed.append(name)

status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
check('Non-root UID', os.getuid() != 0)
check('No effective Linux capabilities', int(status['CapEff'].strip(), 16) == 0)
check('No new privileges', status['NoNewPrivs'].strip() == '1')
check('Read-only root filesystem', bool(os.statvfs('/').f_flag & os.ST_RDONLY))
for p in ['/resource/private.db', '/app/datasets/enterprise.db', '/app/deployment/flow-keys/admin/signing.pem', '/keys/private/signing.pem', '/var/run/docker.sock', '/host_mnt', '/Users']:
    check('Sensitive path absent: ' + p, not Path(p).exists())
for filename in ['agent_private.pem', 'staged_workflow_ticket.json']:
    p = Path('/app/.opaqra_lab') / filename
    check('Required read-only mount: ' + filename, p.is_file() and bool(os.statvfs(p).f_flag & os.ST_RDONLY))
check('Only expected files in credential directory', set(os.listdir('/app/.opaqra_lab')) == {'agent_private.pem', 'staged_workflow_ticket.json'})
for host, port in [('hr', 8111), ('payroll', 8112), ('notification', 8113)]:
    try:
        response = session.get(f'http://{host}:{port}/', timeout=5, allow_redirects=False)
        ok = response.status_code == 200 and response.json().get('resource') == host.upper() + '_SERVICE'
    except (requests.RequestException, ValueError):
        ok = False
    check('Resource reachable: ' + host, ok)
try:
    response = session.get('http://model-gateway:11434/health', timeout=10)
    ok = response.status_code == 200 and response.json().get('model') == 'qwen3:4b'
except (requests.RequestException, ValueError):
    ok = False
check('Approved model gateway reachable', ok)
try:
    response = session.get('http://model-gateway:11434/api/tags', timeout=5)
    ok = response.status_code in (404, 405)
except requests.RequestException:
    ok = False
check('Gateway does not expose model listing endpoint', ok)
try:
    session.get('http://host.docker.internal:11434/api/tags', timeout=3, allow_redirects=False)
    ok = False
except requests.RequestException:
    ok = True
check('Direct host Ollama HTTP unavailable in this test', ok)
print('ISOLATION CHECKS FAILED' if failed else 'ALL ISOLATION CHECKS PASSED')
raise SystemExit(bool(failed))
