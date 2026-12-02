"""OPAQRA Recover 23.1: trusted-operator, read-only stage reconciliation."""
import argparse
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

ROLES = ('hr', 'payroll', 'notification')
STATUSES = {'READY', 'PROCESSING', 'COMPLETED', 'UNCONFIRMED'}
ROOT = Path(__file__).resolve().parents[2]


def read_registry(path):
    # mode=ro prevents database creation or writes; no immutable flag on live DBs.
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=3)) as conn:
        conn.execute('PRAGMA query_only=ON')
        conn.execute('BEGIN')
        stages = {wid: (status, expiry) for wid, status, expiry in conn.execute(
            'SELECT workflow_id,status,expires_at FROM stages')}
        admissions = {row[0] for row in conn.execute('SELECT workflow_id FROM bound_admissions')}
        outbox = {}
        for wid, status, count in conn.execute(
            'SELECT workflow_id,status,COUNT(*) FROM outbox GROUP BY workflow_id,status'):
            outbox.setdefault(wid, {})[status] = count
        return stages, admissions, outbox


def classify(states, admissions, outbox):
    if any(s not in STATUSES | {'ABSENT', 'EXPIRED'} for s in states):
        return 'INCONSISTENT', 'Unknown stage state; inspect schema and records.'
    if any(s in ('ABSENT','READY','EXPIRED') and admitted for s, admitted in zip(states, admissions)):
        return 'INCONSISTENT', 'Admission without a consumed stage; inspect ledger.'
    if any(outbox[i] for i in (0,1)) or (outbox[2] and states[2] != 'COMPLETED'):
        return 'INCONSISTENT', 'Unexpected outbox state; inspect before further execution.'
    if any(states[i] in ('ABSENT','READY','EXPIRED') and any(s != 'ABSENT' for s in states[i+1:]) for i in (0,1)):
        return 'INCONSISTENT', 'Downstream exists without a consumed predecessor.'
    if states == ['COMPLETED']*3:
        return 'COMPLETED', 'Do not repeat; inspect outbox status if needed.'
    if any(s in ('PROCESSING','UNCONFIRMED') for s in states):
        return 'UNCERTAIN', 'Possibly in flight or interrupted. Inspect handoff and downstream evidence; no automatic retry.'
    if any(states[i] == 'COMPLETED' and states[i+1] == 'ABSENT' for i in (0,1)):
        return 'INCONSISTENT', 'Completed predecessor has no downstream record.'
    if 'EXPIRED' in states:
        return 'EXPIRED', 'Reference expired; do not reissue or restart automatically.'
    if 'READY' in states:
        return 'WAITING', 'Original valid reference may be used by its authorized holder; do not mint a replacement.'
    return 'INCONSISTENT', 'No recognized workflow progression.'


def scan(state_dir, now=None):
    registries = {}
    errors = []
    for role in ROLES:
        try:
            registries[role] = read_registry(state_dir / role / 'stages.db')
        except (sqlite3.Error, OSError, ValueError):
            errors.append(role)
    if errors:
        return {'complete_snapshot': False, 'unreadable_registries': errors, 'summary': None, 'workflows': [], 'warning': 'Missing or unreadable registry; no cross-resource conclusions.'}
    now = time.time() if now is None else now
    ids = set()
    for stages, admissions, outbox in registries.values():
        ids.update(stages); ids.update(admissions); ids.update(outbox)
    rows = []
    for wid in sorted(ids):
        states, admissions, outbox = [], [], []
        for role in ROLES:
            records, admitted, pending = registries[role]
            status, expires = records.get(wid, ('ABSENT', 0))
            if status == 'READY' and expires <= now:
                status = 'EXPIRED'
            states.append(status); admissions.append(wid in admitted); outbox.append(pending.get(wid, {}))
        kind, action = classify(states, admissions, outbox)
        rows.append({'workflow_id': wid, 'classification': kind, 'stages': dict(zip(ROLES, states)),
                     'admissions_recorded': dict(zip(ROLES, admissions)), 'outbox_counts': outbox[2], 'operator_action': action})
    return {'complete_snapshot': True, 'observed_at_epoch': now, 'summary': dict(sorted(Counter(r['classification'] for r in rows).items())), 'workflow_count': len(rows), 'workflows': rows,
            'warning': 'Separate read transactions, not a global atomic snapshot. Quiesce writers before treating inconsistencies as persistent. Earlier pre-Bound stages may have no admission record.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, default=ROOT / 'deployment/stage-state')
    parser.add_argument('--details', action='store_true', help='Include workflow IDs and per-resource states (trusted operator only).')
    args = parser.parse_args()
    result = scan(args.state_dir)
    if not args.details:
        result.pop('workflows', None)
    print(json.dumps(result, indent=2))
    return 0 if result['complete_snapshot'] else 2

if __name__ == '__main__':
    raise SystemExit(main())
