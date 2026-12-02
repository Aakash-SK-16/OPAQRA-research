"""Foreground, quota-aware repeated trials of the existing local synthetic benchmark."""
import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / 'deployment/benchmark/results'
BATCHES = ROOT / 'deployment/benchmark/batch-results'
ROLES = {'hr', 'payroll', 'notification'}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get_json(path):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open('http://127.0.0.1:8200' + path, timeout=5) as response:
        return json.loads(response.read(1048576))


def capacity(data):
    policy = data['policy']
    if (policy['principal'], policy['limit_per_resource'], policy['window_seconds']) != ('AGENT001', 3, 300):
        raise ValueError('Unexpected quota policy')
    resources = data['resources']
    if len(resources) != 3 or {r['resource'] for r in resources} != ROLES:
        raise ValueError('Incomplete resource list')
    for r in resources:
        if r['available'] is not True or r['limit'] != 3 or type(r['remaining']) is not int or not 0 <= r['remaining'] <= 3:
            raise ValueError('Invalid or unavailable resource capacity')
    return min(r['remaining'] for r in resources)


def reconcile(data):
    if data['complete_snapshot'] is not True or data.get('unreadable_registries', []):
        raise ValueError('Incomplete reconciliation')
    if set(data['summary']) - {'COMPLETED', 'EXPIRED'} or sum(data['summary'].values()) != data['workflow_count']:
        raise ValueError('Workflow needs operator inspection')


def wait_capacity(get=get_json, clock=time.monotonic, pause=time.sleep):
    start = clock()
    while True:
        reconcile(get('/api/recover'))
        if capacity(get('/api/bound')) >= 1:
            return round((clock() - start)*1000, 3)
        if clock() - start >= 330:
            raise RuntimeError('Capacity wait limit reached')
        print('Quota occupied; checking again in 5 seconds.', flush=True)
        pause(5)


def child(args, timeout=210):
    # Existing scripts emit sanitized progress. Never print captured credentials or exception payloads.
    return subprocess.run([sys.executable] + args, cwd=ROOT, timeout=timeout, check=True)


def verify_report(paths):
    if len(paths) != 1:
        raise ValueError('Expected exactly one new trial report')
    path = next(iter(paths))
    r = json.loads(path.read_text())
    if r.get('schema') != 'OPAQRA-LIVE-BENCHMARK-V1' or r.get('outcome') != 'COMPLETED' or r.get('mode') != 'host_signed_http_no_ai' or r.get('unique_references') != 3:
        raise ValueError('Trial report not successful')
    if len(r['calls']) != 4 or not all(c['http_status'] == 200 and c['allowlist_passed'] is True for c in r['calls']):
        raise ValueError('Trial response validation failed')
    return path.name


def batch(count):
    BATCHES.mkdir(parents=True, exist_ok=True)
    with open(BATCHES / '.batch.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = BATCHES / (uuid.uuid4().hex + '.jsonl')
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as journal:
            def record(event, **fields):
                journal.write(json.dumps({'event':event, 'epoch':time.time(), **fields})+'\n')
                journal.flush()
                os.fsync(journal.fileno())
            record('BATCH_STARTED', requested=count)
            print('Batch journal:', path.relative_to(ROOT), flush=True)
            for i in range(1, count+1):
                record('TRIAL_PLANNED', trial=i)
                before = set(REPORTS.glob('*.json'))
                try:
                    wait_ms = wait_capacity()
                    record('TRIAL_STARTED', trial=i, quota_wait_ms=wait_ms)
                    child(['-m', 'deployment.authorize_staged_workflow'], timeout=30)
                    child(['deployment/benchmark/live_benchmark.py', '--execute'])
                    report = verify_report(set(REPORTS.glob('*.json')) - before)
                    reconcile(get_json('/api/recover'))
                    record('TRIAL_COMPLETED', trial=i, report=report)
                    print(f'Trial {i}/{count} verified.', flush=True)
                except (Exception, KeyboardInterrupt) as exc:
                    record('TRIAL_HALTED', trial=i, error_type=type(exc).__name__, new_reports=sorted(p.name for p in set(REPORTS.glob('*.json')) - before))
                    raise
            record('BATCH_COMPLETED', completed=count)
    print('BATCH COMPLETED; use live_benchmark.py --summary for aggregate latency.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--check', action='store_true')
    g.add_argument('--execute', type=int, metavar='TRIALS')
    a = p.parse_args()
    if a.execute is not None and not 1 <= a.execute <= 30:
        p.error('Trial count must be 1–30')
    try:
        if a.check:
            reconcile(get_json('/api/recover'))
            print('Reconciliation passed; minimum available admissions:', capacity(get_json('/api/bound')))
        else:
            batch(a.execute)
    except (Exception, KeyboardInterrupt) as exc:
        print('BATCH HALTED:', type(exc).__name__, '- reconcile before further execution; no automatic retry', file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
