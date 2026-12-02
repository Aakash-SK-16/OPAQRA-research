"""Read-only, signed Trace prefix checkpoints for OPAQRA. Python 3.9+."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

ROOT = Path(__file__).resolve().parents[2]
ROLES = ('hr', 'payroll', 'notification')
PROTOCOL = 'OPAQRA-TRACE-CHECKPOINT-V1'
FIELDS = 'rowid, event_id, resource, event_type, endpoint, http_status, latency_ms, recorded_at'

class LedgerError(Exception):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def create_file(path, data, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Never replace existing keys or checkpoints.
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def init_keys(key_dir):
    key_dir = Path(key_dir)
    private = key_dir / 'audit_private.pem'
    public = key_dir / 'audit_public.pem'
    if private.exists() or public.exists():
        raise LedgerError('Audit key already exists; do not regenerate it')
    key = Ed25519PrivateKey.generate()
    create_file(private, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    create_file(public, key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo), 0o644)


def public_key(key_dir):
    key = serialization.load_pem_public_key((Path(key_dir) / 'audit_public.pem').read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise LedgerError('Unexpected public key type')
    return key


def fingerprint(key):
    return hashlib.sha256(key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).hexdigest()


def observe(state, prefixes=None):
    """Hash rows in SQLite rowid order; one read transaction per resource."""
    results = {}
    for role in ROLES:
        path = (Path(state) / role / 'security_trace.db').resolve()
        if not path.is_file():
            raise LedgerError('Trace database missing: ' + role)
        head = digest([PROTOCOL, role, 'genesis'])
        count = 0
        target = prefixes[role]['count'] if prefixes is not None else None
        prefix_head = head if target == 0 else None
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            for row in db.execute('SELECT ' + FIELDS + ' FROM security_events ORDER BY rowid'):
                count += 1
                head = digest([PROTOCOL, role, count, head, list(row)])
                if count == target:
                    prefix_head = head
        if prefixes is not None:
            if count < target or prefix_head != prefixes[role]['head']:
                raise LedgerError('Checkpoint mismatch: ' + role + ' (modified, deleted, reordered, or replaced records)')
        results[role] = {'count': count, 'head': head}
    return results


def load_checkpoint(path, key):
    doc = json.loads(Path(path).read_text())
    if set(doc) != {'payload', 'signature'}:
        raise LedgerError('Unexpected checkpoint structure')
    payload = doc['payload']
    try:
        key.verify(bytes.fromhex(doc['signature']), canonical(payload))
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise LedgerError('Checkpoint signature invalid') from exc
    if set(payload) != {'protocol', 'created_at', 'key_fingerprint', 'previous', 'resources'} or payload['protocol'] != PROTOCOL or payload['key_fingerprint'] != fingerprint(key):
        raise LedgerError('Checkpoint metadata invalid')
    if set(payload['resources']) != set(ROLES):
        raise LedgerError('Checkpoint resource set invalid')
    for entry in payload['resources'].values():
        if set(entry) != {'count', 'head'} or type(entry['count']) is not int or entry['count'] < 0 or len(bytes.fromhex(entry['head'])) != 32:
            raise LedgerError('Invalid resource checkpoint')
    return doc


def seal(state, key_dir, output, previous=None):
    key = public_key(key_dir)
    private = serialization.load_pem_private_key((Path(key_dir) / 'audit_private.pem').read_bytes(), password=None)
    if not isinstance(private, Ed25519PrivateKey) or fingerprint(private.public_key()) != fingerprint(key):
        raise LedgerError('Audit key mismatch')
    prior = load_checkpoint(previous, key) if previous else None
    resources = observe(state, prior['payload']['resources'] if prior else None)
    if not all(entry['count'] > 0 for entry in resources.values()):
        raise LedgerError('Each resource needs at least one recorded Trace event')
    payload = {'protocol': PROTOCOL, 'created_at': time.time(), 'key_fingerprint': fingerprint(key), 'previous': digest(prior) if prior else None, 'resources': resources}
    doc = {'payload': payload, 'signature': private.sign(canonical(payload)).hex()}
    create_file(output, canonical(doc) + b'\n')
    return {'checkpoint': str(output), 'fingerprint': fingerprint(key), 'sealed_events': {role: resources[role]['count'] for role in ROLES}}


def verify(state, key_dir, checkpoint):
    doc = load_checkpoint(checkpoint, public_key(key_dir))
    sealed = doc['payload']['resources']
    current = observe(state, sealed)
    return {'status': 'VERIFIED_PREFIX', 'resources': {role: {'sealed': sealed[role]['count'], 'current': current[role]['count'], 'unsealed': current[role]['count'] - sealed[role]['count']} for role in ROLES}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, default=ROOT / 'deployment/stage-state')
    parser.add_argument('--keys', type=Path, default=ROOT / '.opaqra_lab/ledger')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('init')
    s = commands.add_parser('seal')
    s.add_argument('--out', type=Path, required=True)
    p = s.add_mutually_exclusive_group(required=True)
    p.add_argument('--genesis', action='store_true')
    p.add_argument('--previous', type=Path)
    v = commands.add_parser('verify')
    v.add_argument('--checkpoint', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == 'init':
            init_keys(args.keys)
            result = {'status': 'AUDIT_KEY_CREATED', 'fingerprint': fingerprint(public_key(args.keys))}
        elif args.action == 'seal':
            result = seal(args.state, args.keys, args.out, args.previous)
        else:
            result = verify(args.state, args.keys, args.checkpoint)
        print(json.dumps(result, indent=2))
    except (LedgerError, OSError, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
        print('LEDGER HALTED: ' + str(exc), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
