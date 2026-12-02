"""Experimental persistent single-use admission for legacy Key capabilities.
Not wired into any resource API. Authentication must precede this call.
"""
import hashlib
import json
import math
import os
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from opaqra_core.key import CapabilityVerifier


class CapabilityAdmission:
    def __init__(self, path, public_key, resource):
        self.path = Path(path).resolve()
        if not isinstance(resource, str) or not resource:
            raise ValueError('Resource required')
        self.resource = resource
        self.verifier = CapabilityVerifier(public_key)
        self.issuer = hashlib.sha256(public_key.public_bytes(
            Encoding.Raw, PublicFormat.Raw)).hexdigest()
        # Open existing store only: missing state is an error, not fresh admission.
        with closing(self._connect()) as conn:
            if conn.execute('SELECT issuer,resource FROM store_identity').fetchall() != [(self.issuer, self.resource)]:
                raise ValueError('Admission store identity mismatch')
            conn.execute('SELECT capability_id FROM admissions LIMIT 0')

    @classmethod
    def provision(cls, path, public_key, resource):
        path = Path(path).resolve()
        if not isinstance(resource, str) or not resource:
            raise ValueError('Resource required')
        issuer = hashlib.sha256(public_key.public_bytes(Encoding.Raw, PublicFormat.Raw)).hexdigest()
        # Explicit one-time provisioning. Never overwrite a previous store.
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute('CREATE TABLE store_identity(issuer TEXT NOT NULL, resource TEXT NOT NULL)')
            conn.execute('INSERT INTO store_identity VALUES (?,?)', (issuer, resource))
            conn.execute('''CREATE TABLE admissions (
                capability_id TEXT PRIMARY KEY, admitted_at REAL NOT NULL,
                expires_at REAL NOT NULL)''')
        return cls(path, public_key, resource)

    def _connect(self):
        return sqlite3.connect(self.path.as_uri() + '?mode=rw', uri=True, timeout=10)

    def admit(self, capability, *, authenticated_agent, employee_id, operation_id, function):
        """Call only after independently authenticating the agent and selecting the operation.
        Return authorization for ONE admission, not a guarantee of completed effects.
        """
        deny = lambda reason: {'authorized': False, 'reason': reason}
        scope = dict(agent_id=authenticated_agent, resource=self.resource,
                     employee_id=employee_id, operation_id=operation_id, function=function)
        try:
            if not all(isinstance(x, str) and x for x in scope.values()):
                return deny('Invalid scope')
            # Snapshot caller-owned data so validation and insertion use the same claims.
            cap = json.loads(json.dumps(capability, allow_nan=False))
            if not isinstance(cap, dict) or set(cap) != {'payload', 'signature'}:
                return deny('Malformed capability')
            p = cap['payload']
            if not isinstance(p, dict) or set(p) != {
                'capability_id','agent_id','resource','employee_id','operation_id',
                'allowed_function','issued_at','expires_at'}:
                return deny('Malformed capability')
            cid = p['capability_id']
            if not isinstance(cid, str) or str(uuid.UUID(cid)) != cid:
                return deny('Invalid capability identifier')
            for t in (p['issued_at'], p['expires_at']):
                if type(t) not in (int, float) or not math.isfinite(t):
                    return deny('Invalid lifetime')
            if not 0 < p['expires_at'] - p['issued_at'] <= 300:
                return deny('Invalid lifetime')
            if not self.verifier.verify(cap, **scope)['authorized']:
                return deny('Invalid authorization')
            with closing(self._connect()) as conn, conn:
                conn.execute('BEGIN IMMEDIATE')
                if conn.execute('SELECT issuer,resource FROM store_identity').fetchall() != [(self.issuer, self.resource)]:
                    return deny('Store identity mismatch')
                now = time.time()
                if not p['issued_at'] <= now < p['expires_at']:
                    return deny('Expired or not yet valid')
                cur = conn.execute('INSERT INTO admissions VALUES (?,?,?) ON CONFLICT(capability_id) DO NOTHING',
                                   (cid, now, p['expires_at']))
                if cur.rowcount != 1:
                    return deny('Capability already admitted')
            # Return only after transaction commits.
            return {'authorized': True, 'reason': 'Single-use admission committed'}
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, sqlite3.Error, RecursionError):
            return deny('Invalid capability or unavailable admission store')
