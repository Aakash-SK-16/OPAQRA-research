"""Local, fixed-scope security test runner. Never accepts commands or targets."""
import hmac
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

import requests
from fastapi import FastAPI, Header, HTTPException
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from opaqra_core.proof import RequestSigner, canonical
from opaqra_core.workflow_reference import WorkflowReferenceRegistry

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / '.opaqra_lab'
DB = LAB / 'security_history.db'
LOCK = threading.Lock()
BASE = 'http://127.0.0.1:8101'
COMPOSE = ['docker', 'compose', '-p', 'opaqra-distributed', '-f', str(ROOT / 'compose.distributed.yml')]
app = FastAPI(title='OPAQRA Security Laboratory')

with closing(sqlite3.connect(DB)) as c, c:
    c.execute('''CREATE TABLE IF NOT EXISTS results (
        id INTEGER PRIMARY KEY, test TEXT NOT NULL, scope TEXT NOT NULL,
        status TEXT NOT NULL, detail TEXT NOT NULL, latency_ms REAL NOT NULL,
        recorded_at REAL NOT NULL)''')

def authenticate(token):
    if not token or not hmac.compare_digest(token, (LAB / 'operator_token').read_text().strip()):
        raise HTTPException(401, 'Invalid operator authorization')

def expect(condition, message):
    if not condition:
        raise AssertionError(message)

def entry():
    r = requests.post(BASE + '/start', json={}, timeout=8, allow_redirects=False)
    expect(r.status_code == 404, f'Legacy endpoint returned HTTP {r.status_code}; expected 404')
    r = requests.post(BASE + '/workflow/references', json={}, timeout=8, allow_redirects=False)
    expect(r.status_code == 401, f'Unsigned request returned HTTP {r.status_code}; expected 401')
    return 'Legacy endpoint HTTP 404; unsigned request HTTP 401'

def identity():
    path = '/workflow/references'
    body = canonical({'ticket': {}})
    headers = RequestSigner(Ed25519PrivateKey.generate()).sign('POST', path, body)
    r = requests.post(BASE + path, data=body, headers=headers, timeout=8, allow_redirects=False)
    expect(r.status_code == 401 and r.json().get('detail') == 'Invalid agent signature', f'Unexpected authentication result HTTP {r.status_code}')
    return 'Untrusted signing key rejected: HTTP 401'

def references():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / 'references.db'
        registry = WorkflowReferenceRegistry(path)
        ref = registry.issue('lab-1', 'ticket-1', 'AGENT001', time.time()+60)['reference']
        def rejected(action):
            try: action()
            except ValueError: return
            raise AssertionError('Invalid reference operation accepted')
        rejected(lambda: registry.consume(ref, 'lab-1', 'ticket-2', 'AGENT001'))
        rejected(lambda: registry.consume(ref, 'lab-1', 'ticket-1', 'AGENT002'))
        expect(registry.consume(ref, 'lab-1', 'ticket-1', 'AGENT001'), 'Valid reference rejected')
        reopened = WorkflowReferenceRegistry(path)
        rejected(lambda: reopened.consume(ref, 'lab-1', 'ticket-1', 'AGENT001'))
        expired = registry.issue('lab-2', 'ticket-2', 'AGENT001', time.time()+60)['reference']
        with closing(sqlite3.connect(path)) as c, c:
            c.execute('UPDATE workflow_references SET expires_at=0 WHERE workflow_id=?', ('lab-2',))
        rejected(lambda: registry.consume(expired, 'lab-2', 'ticket-2', 'AGENT001'))
    return 'Valid consumption, wrong scope, persistent replay rejection and forced expiry verified'

def suite(filename, marker, summary):
    # Fixed filenames only. Existing local tests use temporary databases.
    p = subprocess.run([sys.executable, '-B', str(ROOT / filename)], cwd=ROOT,
                       capture_output=True, text=True, timeout=45)
    expect(p.returncode == 0 and marker in p.stdout, 'Test suite did not report successful completion')
    return summary

def isolation():
    # Read-only schema checks inside each assigned container.
    code = '''import os, sqlite3, json
from pathlib import Path
with sqlite3.connect("file:/resource/private.db?mode=ro", uri=True) as c:
    cols = [r[1] for r in c.execute("PRAGMA table_info(employees)")]
print(json.dumps({"columns": sorted(cols), "full_db": Path("/app/datasets/enterprise.db").exists(), "agent_key": Path("/app/.opaqra_lab/agent_private.pem").exists(), "socket": Path("/var/run/docker.sock").exists(), "own_keys": sorted(p.name for p in Path("/keys/private").iterdir())}))'''
    import json
    expected = {'hr': ['department','eligible','employee_id'], 'payroll':['employee_id','salary'], 'notification':['email','employee_id','name']}
    for role, fields in expected.items():
        p = subprocess.run(COMPOSE + ['exec','-T',role,'python','-c',code], cwd=ROOT, capture_output=True,text=True,timeout=10,check=True)
        result = json.loads(p.stdout)
        expect(result['columns']==fields and not any(result[k] for k in ('full_db','agent_key','socket')) and result['own_keys']==['encryption.pem','signing.pem'], f'{role}: unexpected schema or mounted paths')
    return 'Three resource schemas and selected sensitive mount paths verified'

TESTS = {
    'entry': ('Live API', entry),
    'identity': ('Live API', identity),
    'references': ('Isolated registry', references),
    'handoff': ('Isolated suite', lambda: suite('test_handoff.py','ALL 12 SECURE HANDOFF TESTS PASSED','12 handoff checks passed')),
    'bound': ('Isolated suite', lambda: suite('test_bound.py','ALL 6 DISCLOSURE CONTROL TESTS PASSED','6 disclosure checks passed')),
    'flow': ('Isolated suite', lambda: suite('test_flow.py','ALL 10 WORKFLOW CONTINUITY TESTS PASSED','10 workflow checks passed')),
    'isolation': ('Live containers', isolation),
}

def run_one(name):
    scope, fn = TESTS[name]
    start = time.perf_counter()
    try:
        detail, status = fn(), 'PASS'
    except AssertionError as e:
        detail, status = str(e), 'FAIL'
    except Exception:
        detail, status = 'Test unavailable or interrupted; check local services and test files.', 'ERROR'
    row = dict(test=name,scope=scope,status=status,detail=detail,latency_ms=round((time.perf_counter()-start)*1000,3),recorded_at=time.time())
    with closing(sqlite3.connect(DB)) as c, c:
        c.execute('INSERT INTO results(test,scope,status,detail,latency_ms,recorded_at) VALUES (:test,:scope,:status,:detail,:latency_ms,:recorded_at)',row)
    return row

@app.get('/')
def health(): return {'service':'OPAQRA Security Laboratory','status':'online'}

@app.post('/api/tests/{name}')
def run(name: str, x_operator_token: str = Header(default='')):
    authenticate(x_operator_token)
    if name != 'all' and name not in TESTS: raise HTTPException(404,'Unknown test')
    if not LOCK.acquire(blocking=False): raise HTTPException(409,'A test is already running')
    try: return {'results':[run_one(n) for n in (TESTS if name=='all' else [name])]}
    finally: LOCK.release()

@app.get('/api/history')
def history(x_operator_token: str = Header(default='')):
    authenticate(x_operator_token)
    with closing(sqlite3.connect(DB)) as c:
        c.row_factory=sqlite3.Row
        return {'results':[dict(r) for r in c.execute('SELECT test,scope,status,detail,latency_ms,recorded_at FROM results ORDER BY id DESC LIMIT 100')]}
