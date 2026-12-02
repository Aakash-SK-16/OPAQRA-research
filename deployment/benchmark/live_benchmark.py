"""One explicitly authorized synthetic OPAQRA workflow. No automatic retries or quota changes."""
import argparse
import json
import math
import os
import platform
import re
import sqlite3
import statistics
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROLES = ('hr', 'payroll', 'notification')
ROUTES = (
    ('start', 8111, '/stage/hr/start', 'HR', 'HR_SERVICE'),
    ('hr', 8111, '/stage/hr/execute', 'PAYROLL', 'PAYROLL_SERVICE'),
    ('payroll', 8112, '/stage/payroll/execute', 'NOTIFICATION', 'NOTIFICATION_SERVICE'),
    ('notification', 8113, '/stage/notification/execute', 'COMPLETED', None),
)
REPORTS = ROOT / 'deployment' / 'benchmark' / 'results'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode('utf-8')


def validate(stage, resource, data, seen):
    if not isinstance(data, dict):
        raise ValueError('Response is not an object')
    if stage == 'COMPLETED':
        if data != {'stage': 'COMPLETED', 'status': 'completed', 'notifications': 'prepared', 'reference_status': 'consumed'}:
            raise ValueError('Unexpected completion response')
        return None
    required = {'stage': stage, 'resource': resource}
    if stage != 'HR':
        required['reference_status'] = 'consumed'
    if set(data) != set(required) | {'reference'} or any(data.get(k) != v for k, v in required.items()):
        raise ValueError('Response fails strict field/value allowlist')
    ref = data['reference']
    if not isinstance(ref, str) or not re.fullmatch(r'opq_stage_[A-Za-z0-9_-]{32,100}', ref) or ref in seen:
        raise ValueError('Invalid or repeated opaque reference')
    seen.add(ref)
    return ref


def snapshot(root, wid):
    result = {}
    for role in ROLES:
        db = root / 'deployment' / 'stage-state' / role / 'stages.db'
        with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=3)) as c:
            c.execute('PRAGMA query_only=ON')
            c.execute('BEGIN')
            stage = c.execute('SELECT status FROM stages WHERE workflow_id=?', (wid,)).fetchone()
            admissions = c.execute('SELECT COUNT(*) FROM bound_admissions WHERE workflow_id=?', (wid,)).fetchone()[0]
            outbox = dict(c.execute('SELECT status, COUNT(*) FROM outbox WHERE workflow_id=? GROUP BY status', (wid,)))
            result[role] = {'stage': stage[0] if stage else None, 'admissions': admissions, 'outbox_counts': outbox}
    return result


def verify_state(state, completed):
    for role in ROLES:
        expected = {'stage': 'COMPLETED' if completed else None,
                    'admissions': 1 if completed else 0,
                    'outbox_counts': {'PENDING': 2} if completed and role == 'notification' else {}}
        if state[role] != expected:
            raise ValueError('Unexpected persistent state for ' + role)


def stats(values):
    values = sorted(values)
    return {'n': len(values), 'min_ms': round(values[0], 3), 'median_ms': round(statistics.median(values), 3),
            'p95_nearest_rank_ms': round(values[math.ceil(.95 * len(values)) - 1], 3), 'max_ms': round(values[-1], 3)}


def save(report):
    REPORTS.mkdir(parents=True, exist_ok=True)
    path = REPORTS / (report['run_id'] + '.json')
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print('Report:', path.relative_to(ROOT))


def run():
    import requests
    from cryptography.hazmat.primitives import serialization
    sys.path.insert(0, str(ROOT))
    from opaqra_core.proof import StagedRequestSigner
    ticket = json.loads((ROOT / '.opaqra_lab/staged_workflow_ticket.json').read_text())
    claims = ticket['payload']
    wid = claims['workflow_id']
    admin = serialization.load_pem_public_key((ROOT / 'deployment/flow-keys/public/admin_signing.pem').read_bytes())
    admin.verify(bytes.fromhex(ticket['signature']), canonical(claims))
    if any(claims.get(k) != v for k, v in {'protocol':'OPAQRA-STAGED-V1','principal':'AGENT001','department':'Engineering','operation':'prepare_bonus_notifications','bonus_percent':10}.items()) or claims['expires_at'] - time.time() < 180:
        raise ValueError('Fresh fixed-policy authorization required')
    key = serialization.load_pem_private_key((ROOT / '.opaqra_lab/agent_private.pem').read_bytes(), password=None)
    signer = StagedRequestSigner(key)
    verify_state(snapshot(ROOT, wid), False)
    report = {'schema': 'OPAQRA-LIVE-BENCHMARK-V1', 'run_id': uuid.uuid4().hex, 'started_at_epoch': time.time(),
              'platform': platform.system(), 'machine': platform.machine(), 'python': platform.python_version(),
              'proof_protocol':'OPAQRA-POP-V2', 'mode':'host_signed_http_no_ai', 'outcome':'INCOMPLETE', 'calls': []}
    seen = set()
    ref = None
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.get('http://127.0.0.1:8200/api/bound', timeout=10, allow_redirects=False)
            response.raise_for_status()
            resources = response.json()['resources']
            if {r['resource'] for r in resources} != set(ROLES) or len(resources) != 3 or not all(r['available'] and r['remaining'] >= 1 for r in resources):
                raise RuntimeError('Insufficient or unavailable operation capacity')
            report['capacity_before'] = {r['resource']:r['remaining'] for r in resources}
            for role, port, _, _, _ in ROUTES:
                if role == 'start':
                    continue
                if session.get('http://127.0.0.1:%s/' % port, timeout=5, allow_redirects=False).status_code != 200:
                    raise RuntimeError('Resource unavailable: ' + role)
            workflow_start = time.perf_counter()
            for name, port, route, expected, resource in ROUTES:
                payload = {'ticket': ticket}
                if ref is not None:
                    payload['reference'] = ref
                t = time.perf_counter()
                body = canonical(payload)
                headers = signer.sign('POST', route, body)
                with session.post('http://127.0.0.1:%s%s' % (port, route), data=body, headers=headers, timeout=40, allow_redirects=False) as response:
                    call = {'stage':name, 'http_status':response.status_code, 'response_bytes':len(response.content), 'allowlist_passed':False}
                    report['calls'].append(call)
                    if response.status_code != 200:
                        raise RuntimeError('Unexpected HTTP status at ' + name)
                    ref = validate(expected, resource, response.json(), seen)
                    call['latency_ms'] = round((time.perf_counter() - t)*1000, 3)
                    call['allowlist_passed'] = True
                    print('%s HTTP 200 | %.3f ms | response allowlist PASS' % (name.upper(), call['latency_ms']), flush=True)
            report['workflow_ms'] = round((time.perf_counter() - workflow_start)*1000, 3)
        state = snapshot(ROOT, wid)
        verify_state(state, True)
        if len(seen) != 3:
            raise ValueError('Expected three distinct references')
        report.update(outcome='COMPLETED', unique_references=len(seen), persistent_state=state,
                      total_response_bytes=sum(c['response_bytes'] for c in report['calls']))
    except Exception as exc:
        report['error_type'] = type(exc).__name__
        save(report)
        raise
    save(report)
    print('BENCHMARK PASS | %.3f ms | exactly one admission per resource | two pending notifications' % report['workflow_ms'])


def summary():
    reports = [json.loads(p.read_text()) for p in sorted(REPORTS.glob('*.json'))]
    reports = [r for r in reports if r.get('schema') == 'OPAQRA-LIVE-BENCHMARK-V1']
    ok = [r for r in reports if r['outcome'] == 'COMPLETED']
    out = {'attempts_recorded':len(reports), 'completed':len(ok), 'incomplete':len(reports)-len(ok), 'proof_protocol':'OPAQRA-POP-V2', 'mode':'host_signed_http_no_ai'}
    if ok:
        out['workflow'] = stats([r['workflow_ms'] for r in ok])
        out['stages'] = {name:stats([c['latency_ms'] for r in ok for c in r['calls'] if c['stage']==name]) for name, *_ in ROUTES}
        out['response_allowlist_passes'] = sum(c['allowlist_passed'] for r in ok for c in r['calls'])
        out['response_bytes_per_workflow'] = [r['total_response_bytes'] for r in ok]
    out['warning'] = 'Successful runs only for latency; incomplete attempts reported separately. Small samples do not establish stable P95. No cross-architecture comparison yet.'
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--execute', action='store_true')
    group.add_argument('--summary', action='store_true')
    args = parser.parse_args()
    try:
        run() if args.execute else summary()
    except Exception as exc:
        print('BENCHMARK HALTED:', type(exc).__name__, '- reconcile before retry; no automatic retry', file=sys.stderr)
        sys.exit(1)
