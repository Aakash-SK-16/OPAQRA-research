"""Explicit local audit trust enrollment. No automatic key/checkpoint discovery."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from deployment.ledger import ledger

ROOT = Path(__file__).resolve().parents[2]
KEYS = ROOT / '.opaqra_lab/ledger'
STATE = ROOT / 'deployment/stage-state'
NAME = re.compile(r'checkpoint-[A-Za-z0-9_-]+\.json\Z')
HEX = re.compile(r'[0-9a-f]{64}\Z')


def checkpoint_path(keys, name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ledger.LedgerError('Invalid checkpoint filename')
    return Path(keys) / 'checkpoints' / name


def read_pin(keys):
    obj = json.loads((Path(keys) / 'trust.json').read_text())
    if (not isinstance(obj, dict) or set(obj) != {'fingerprint', 'checkpoint', 'digest'}
            or any(not isinstance(obj[k], str) or not HEX.fullmatch(obj[k]) for k in ('fingerprint', 'digest'))):
        raise ledger.LedgerError('Invalid trust record')
    checkpoint_path(keys, obj['checkpoint'])
    return obj


def verified_document(keys, pin):
    key = ledger.public_key(keys)
    if ledger.fingerprint(key) != pin['fingerprint']:
        raise ledger.LedgerError('Audit identity mismatch')
    doc = ledger.load_checkpoint(checkpoint_path(keys, pin['checkpoint']), key)
    if ledger.digest(doc) != pin['digest']:
        raise ledger.LedgerError('Pinned checkpoint digest mismatch')
    return doc


def verify_pin(state, keys, pin):
    doc = verified_document(keys, pin)
    sealed = doc['payload']['resources']
    current = ledger.observe(state, sealed)
    return {r: {'sealed': sealed[r]['count'], 'current': current[r]['count'],
                'unsealed': current[r]['count'] - sealed[r]['count']} for r in ledger.ROLES}


def enroll(state, keys, name, expected, advance=False):
    keys = Path(keys)
    if not isinstance(expected, str) or not HEX.fullmatch(expected):
        raise ledger.LedgerError('Expected public key fingerprint required')
    if not keys.is_dir():
        raise ledger.LedgerError('Audit identity not initialized')
    fd = os.open(keys / 'trust.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = keys / 'trust.json'
        if not advance and path.exists():
            raise ledger.LedgerError('Trust already enrolled; use advance for the next linked checkpoint')
        key = ledger.public_key(keys)
        if ledger.fingerprint(key) != expected:
            raise ledger.LedgerError('Expected fingerprint does not match local public key')
        doc = ledger.load_checkpoint(checkpoint_path(keys, name), key)
        if advance:
            previous = read_pin(keys)
            if previous['fingerprint'] != expected:
                raise ledger.LedgerError('Audit identity change not supported')
            prior = verified_document(keys, previous)
            ledger.observe(state, prior['payload']['resources'])
            if doc['payload']['previous'] != previous['digest']:
                raise ledger.LedgerError('New checkpoint does not link to current pinned checkpoint')
            if any(doc['payload']['resources'][r]['count'] < prior['payload']['resources'][r]['count'] for r in ledger.ROLES):
                raise ledger.LedgerError('Checkpoint would shorten authenticated history')
        ledger.observe(state, doc['payload']['resources'])
        pin = {'fingerprint': expected, 'checkpoint': name, 'digest': ledger.digest(doc)}
        data = ledger.canonical(pin) + b'\n'
        if not advance:
            ledger.create_file(path, data)
        else:
            fd, tmp = tempfile.mkstemp(prefix='.trust-', dir=keys)
            try:
                with os.fdopen(fd, 'wb') as f:
                    f.write(data); f.flush(); os.fsync(f.fileno())
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
        return pin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('pin', 'advance', 'status'))
    parser.add_argument('--checkpoint')
    parser.add_argument('--fingerprint')
    args = parser.parse_args()
    try:
        if args.action == 'status':
            pin = read_pin(KEYS)
            print(json.dumps({'status': 'VERIFIED_PREFIX', **pin, 'resources': verify_pin(STATE, KEYS, pin)}, indent=2))
        else:
            print(json.dumps({'status': 'TRUST_PINNED', **enroll(STATE, KEYS, args.checkpoint, args.fingerprint, args.action == 'advance')}, indent=2))
    except (OSError, ValueError, TypeError, KeyError, ledger.LedgerError) as exc:
        print('TRUST HALTED: ' + type(exc).__name__ + ' (inspect local audit identity and checkpoint)', file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
