"""Time the existing local recovery labs; never reset budgets or retry execution."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time
import uuid

from live_benchmark import ROOT, snapshot, verify_state, stats

REPORTS = ROOT / 'deployment/benchmark/recovery-results'
SCHEMA = 'OPAQRA-RECOVERY-BENCHMARK-V1'
REVISION = '25.4.1'
COMPOSE = ['docker', 'compose', '-p', 'opaqra-stage', '-f', 'compose.stage.yml',
           '-f', 'compose.agent-isolation.yml', '-f', 'compose.mcp.yml']


def preflight():
    # Check exactly the Compose configuration used by the child recovery labs.
    if not os.environ.get('OPAQRA_OLLAMA_VERSION', '').strip():
        raise RuntimeError('Export OPAQRA_OLLAMA_VERSION before running recovery benchmarks')
    for command, label in [(COMPOSE + ['config', '--quiet'], 'Compose configuration'),
                           (['docker', 'info', '--format', '{{.ServerVersion}}'], 'Docker daemon')]:
        try:
            result = subprocess.run(command, cwd=ROOT, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(label + ' unavailable; inspect locally') from exc
        if result.returncode != 0:
            raise RuntimeError(label + ' check failed; inspect locally')
    print('PREFLIGHT PASSED - Compose configuration and Docker daemon', flush=True)


def child_error_category(line):
    # Do not expose arbitrary subprocess output, tracebacks or credential values.
    match = re.fullmatch(r'TEST HALTED: (CalledProcessError|FileNotFoundError|PermissionError|AssertionError|RuntimeError|ValueError|Timeout|ConnectionError|InvalidSignature|OperationalError) - reconcile before (?:any retry|retrying)', line.strip())
    if match:
        return match.group(1)
    if 'OPAQRA_OLLAMA_VERSION' in line and ('required' in line.lower() or 'missing' in line.lower() or 'set opaqra_ollama_version' in line.lower()):
        return 'COMPOSE_REQUIRED_VARIABLE'
    return None

CASES = {
    'receipt': ('test_live_receipt.py', (
        'PASS - Unsigned receipt rejected',
        'PASS - Receipt unavailable before completion',
        'PASS - Completion committed; response body discarded',
        'PASS - Notification killed after commit and restarted',
        'PASS - Resource signature verified; repeated receipt identical',
        'PASS - Wrong reference rejected',
        'PASS - Execution replay rejected',
        'PASS - Admissions and outbox unchanged after receipt retrieval and replay',
        'LIVE RECEIPT TEST PASSED; notifications prepared only'), 2, 4),
    'handoff': ('test_live_handoff.py', (
        'PASS - HR committed; successor response body discarded',
        'PASS - Signed recovery; old successor hash replaced; no new admission',
        'PASS - Original HR execution replay rejected',
        'PASS - Payroll and Notification completed under original ticket and workflow',
        'PASS - Exactly one admission per resource; two pending notifications',
        'LIVE HANDOFF RECOVERY PASSED; notifications prepared only'), 0, 3),
}


def measure(command, markers, start_index, end_index):
    start = time.perf_counter()
    observed = []
    diagnostics = []
    # Only allowlisted messages are displayed or retained; never save child output.
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors='replace',
                          bufsize=1) as process:
        for line in process.stdout:
            category = child_error_category(line)
            if category and category not in diagnostics:
                diagnostics.append(category)
                print("Child diagnostic:", category, flush=True)
            if len(observed) < len(markers) and line.strip() == markers[len(observed)]:
                observed.append(round((time.perf_counter()-start)*1000, 3))
                print(line.strip(), flush=True)
        status = process.wait()
    result = {'exit_code': status, 'observed_markers': len(observed),
              'expected_markers': len(markers),
              'total_test_ms': round((time.perf_counter()-start)*1000, 3)}
    if diagnostics:
        result['child_diagnostics'] = diagnostics
    if status == 0 and len(observed) == len(markers):
        result['recovery_interval_ms'] = round(observed[end_index]-observed[start_index], 3)
        result['recovery_start_marker'] = markers[start_index]
        result['recovery_end_marker'] = markers[end_index]
    return result


def save(report):
    REPORTS.mkdir(parents=True, exist_ok=True)
    path = REPORTS / (report['run_id'] + '.json')
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print('Report:', path.relative_to(ROOT))


def run(case):
    if not __debug__:
        raise RuntimeError('Run Python without optimization')
    preflight()
    import requests
    script, markers, start_index, end_index = CASES[case]
    path = ROOT / 'deployment/recover' / script
    if not path.is_file():
        raise ValueError('Existing recovery script missing')
    ticket = json.loads((ROOT / '.opaqra_lab/staged_workflow_ticket.json').read_text())
    claims = ticket['payload']
    if claims['expires_at'] - time.time() < 180:
        raise ValueError('Fresh authorization required')
    wid = claims['workflow_id']
    verify_state(snapshot(ROOT, wid), False)
    with requests.Session() as session:
        session.trust_env = False
        response = session.get('http://127.0.0.1:8200/api/bound', timeout=10, allow_redirects=False)
        response.raise_for_status()
        resources = response.json()['resources']
        if len(resources) != 3 or {r['resource'] for r in resources} != {'hr','payroll','notification'} or not all(r['available'] and r['remaining'] >= 1 for r in resources):
            raise RuntimeError('Insufficient resource capacity')
        for port in (8111, 8112, 8113):
            health = session.get('http://127.0.0.1:%d/' % port, timeout=5, allow_redirects=False)
            if health.status_code != 200:
                raise RuntimeError('Resource health check failed')
    report = {'schema':SCHEMA, 'run_id':uuid.uuid4().hex, 'case':case,
              'started_at_epoch':time.time(), 'outcome':'INCOMPLETE',
              'mode':'existing_live_recovery_lab_no_ai', 'harness_revision': REVISION}
    try:
        # -E ignores PYTHONOPTIMIZE; the existing receipt lab uses assertions.
        result = measure([sys.executable, '-E', '-u', str(path), '--execute'], markers, start_index, end_index)
        report.update(result)
        if result['exit_code'] != 0 or result['observed_markers'] != len(markers):
            raise RuntimeError('Recovery lab did not complete its expected sequence')
        verify_state(snapshot(ROOT, wid), True)
        report.update(outcome='COMPLETED', exactly_one_admission_per_resource=True,
                      pending_notifications=2)
    except BaseException as exc:
        report['error_type'] = type(exc).__name__
        save(report)
        raise
    save(report)
    print(json.dumps(report, indent=2))


def summarize(reports):
    result = {}
    for case in CASES:
        group = [r for r in reports if r.get('schema') == SCHEMA and r['case'] == case]
        passed = [r for r in group if r['outcome'] == 'COMPLETED']
        result[case] = {'attempts_recorded':len(group), 'completed':len(passed),
                        'incomplete':len(group)-len(passed)}
        if passed:
            for k in ('total_test_ms','recovery_interval_ms'):
                result[case][k] = stats([r[k] for r in passed])
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--execute', choices=CASES)
    group.add_argument('--summary', action='store_true')
    group.add_argument('--preflight', action='store_true')
    args = p.parse_args()
    try:
        if args.preflight:
            preflight()
        elif args.execute:
            run(args.execute)
        else:
            reports = [json.loads(p.read_text()) for p in REPORTS.glob('*.json')]
            print(json.dumps({'cases':summarize(reports), 'warning':'Marker-arrival intervals include subprocess and Docker overhead. Different cases have different endpoints. Failed attempts excluded from latency; no stable P95 from small samples. Expired HR recovery not timed.'}, indent=2))
    except Exception as exc:
        print('RECOVERY BENCHMARK HALTED:', type(exc).__name__, '- reconcile; no automatic retry', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
