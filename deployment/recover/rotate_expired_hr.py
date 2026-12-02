"""Offline operator-only recovery of expired, never-admitted HR stages."""
import argparse
import hashlib
import json
import os
import secrets
import sqlite3
import subprocess
import time
import uuid
from contextlib import closing
from pathlib import Path
from cryptography.hazmat.primitives import serialization

ROOT = Path(__file__).resolve().parents[2]
ROLES = ('hr', 'payroll', 'notification')


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':')).encode('utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def connect(state, role, mode='ro'):
    return sqlite3.connect((state / role / 'stages.db').resolve().as_uri() + '?mode=' + mode, uri=True, timeout=5)


def evidence(conn, wid):
    stage = conn.execute('SELECT status,expires_at,reference_hash,ticket_hash,principal,payload FROM stages WHERE workflow_id=?', (wid,)).fetchone()
    admitted = conn.execute('SELECT 1 FROM bound_admissions WHERE workflow_id=?', (wid,)).fetchone()
    outbox = conn.execute('SELECT 1 FROM outbox WHERE workflow_id=?', (wid,)).fetchone()
    return stage, admitted, outbox


def eligible(state, hr, wid, now):
    stage, admitted, outbox = evidence(hr, wid)
    if not stage or stage[0] != 'READY' or stage[1] > now or admitted or outbox or stage[4] != 'AGENT001' or json.loads(stage[5]) != {}:
        raise ValueError('Not an expired, unadmitted HR-only stage')
    for role in ROLES[1:]:
        with closing(connect(state, role)) as conn:
            conn.execute('BEGIN')
            if any(evidence(conn, wid)):
                raise ValueError('Downstream evidence exists; recovery refused')
    return stage


def sign(key, payload):
    return {'payload': payload, 'signature': key.sign(canonical(payload)).hex()}


def rotate(state, wid, admin, admin_public, agent_public_bytes, bundle_path, now=None):
    # Only invoke while all resource writers are stopped. Local operator trusted.
    uuid.UUID(wid)
    now = time.time() if now is None else now
    with closing(connect(state, 'hr', 'rw')) as hr:
        hr.execute('BEGIN IMMEDIATE')
        old = eligible(state, hr, wid, now)
        reference = 'opq_stage_' + secrets.token_urlsafe(32)
        ticket = sign(admin, {'protocol':'OPAQRA-STAGED-V1', 'workflow_id':wid,
            'principal':'AGENT001', 'department':'Engineering',
            'operation':'prepare_bonus_notifications', 'bonus_percent':10,
            'issued_at':int(now), 'expires_at':int(now)+300,
            'agent_key_fingerprint':digest(agent_public_bytes)})
        admin_public.verify(bytes.fromhex(ticket['signature']), canonical(ticket['payload']))
        new_hash = digest(reference.encode('utf-8'))
        new_ticket_hash = digest(canonical(ticket))
        receipt = sign(admin, {'protocol':'OPAQRA-RECOVERY-V1', 'recovery_id':str(uuid.uuid4()),
            'workflow_id':wid, 'resource':'HR_SERVICE', 'action':'rotate_expired_unadmitted_hr',
            'old_reference_hash':old[2], 'old_ticket_hash':old[3],
            'new_reference_hash':new_hash, 'new_ticket_hash':new_ticket_hash,
            'issued_at':now, 'reference_expires_at':min(now+120, ticket['payload']['expires_at'])})
        admin_public.verify(bytes.fromhex(receipt['signature']), canonical(receipt['payload']))
        hr.execute('''CREATE TABLE IF NOT EXISTS recovery_receipts (
            recovery_id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, old_reference_hash TEXT UNIQUE NOT NULL,
            receipt_json TEXT NOT NULL)''')
        # Persist credentials first: a crash after commit cannot lose the new reference.
        # A bundle from a failed transaction is unusable at the resource.
        bundle = {'ticket':ticket, 'reference':reference, 'receipt':receipt}
        fd = os.open(str(bundle_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as handle:
            json.dump(bundle, handle)
            handle.flush()
            os.fsync(handle.fileno())
        # Persist the directory entry before committing the database.
        dfd = os.open(str(bundle_path.parent), os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
        changed = hr.execute('''UPDATE stages SET reference_hash=?,ticket_hash=?,expires_at=?
            WHERE workflow_id=? AND status='READY' AND reference_hash=? AND ticket_hash=? AND expires_at<=?''',
            (new_hash, new_ticket_hash, receipt['payload']['reference_expires_at'], wid, old[2], old[3], now)).rowcount
        if changed != 1:
            raise ValueError('Stage changed; rotation refused')
        hr.execute('INSERT INTO recovery_receipts VALUES (?,?,?,?)', (receipt['payload']['recovery_id'], wid, old[2], canonical(receipt).decode()))
        hr.commit()
        return receipt['payload']['recovery_id']


def require_stopped():
    # Docker must be available; refuse on command failure.
    for role in ROLES:
        result = subprocess.run(['docker','ps','-q','--filter','label=com.docker.compose.project=opaqra-stage',
            '--filter','label=com.docker.compose.service='+role], check=True, capture_output=True, text=True)
        if result.stdout.strip():
            raise ValueError('Stop all staged resource services before recovery')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workflow_id')
    parser.add_argument('--approve', action='store_true', required=True)
    args = parser.parse_args()
    try:
        require_stopped()
        wid = str(uuid.UUID(args.workflow_id))
        keys = ROOT / 'deployment/flow-keys'
        admin = serialization.load_pem_private_key((keys/'admin/signing.pem').read_bytes(), password=None)
        pub = serialization.load_pem_public_key((keys/'public/admin_signing.pem').read_bytes())
        agent_pub = (keys/'public/agent_signing.pem').read_bytes()
        bundle = ROOT / '.opaqra_lab' / ('recovery-' + wid + '-' + uuid.uuid4().hex + '.json')
        rid = rotate(ROOT/'deployment/stage-state', wid, admin, pub, agent_pub, bundle)
        print('RECOVERY COMMITTED')
        print('Workflow:', wid)
        print('Recovery receipt:', rid)
        print('Bundle:', bundle)
        print('Reference TTL: 120 seconds. Resume promptly; never share bundle contents.')
    except Exception as exc:
        # No credentials, raw payload or database contents in error output.
        print('RECOVERY NOT CONFIRMED:', type(exc).__name__)
        if isinstance(exc, ValueError) and str(exc) in {'Stop all staged resource services before recovery','Not an expired, unadmitted HR-only stage','Downstream evidence exists; recovery refused','Stage changed; rotation refused'}:
            print(str(exc))
        print('Inspect reconciliation before retrying. A bundle may exist even if commit failed.')
        return 1
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
