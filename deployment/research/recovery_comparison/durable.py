"""Derived comparison adapter: authenticated encrypted-reference retrieval.
Derived from pinned ReferenceRecovery; identical authorization checks, different final operation.
"""
import hashlib
import json
import math
import secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
import time
from contextlib import closing

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from opaqra_core.handoff import canonical
from opaqra_core.proof import ResourceRequestVerifier
from deployment.research.atomic_handoff.receiver import AtomicReceiver

PROTOCOL = 'OPAQRA-REFERENCE-RECOVERY-V1'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signed_payload(document, public_key):
    if not isinstance(document, dict) or set(document) != {'payload', 'signature'}:
        raise ValueError('Invalid signed document')
    payload = document['payload']
    if not isinstance(payload, dict):
        raise ValueError('Invalid signed payload')
    try:
        public_key.verify(bytes.fromhex(document['signature']), canonical(payload))
    except (InvalidSignature, TypeError, ValueError):
        raise ValueError('Invalid document signature') from None
    return payload


def valid_interval(payload, now, limit):
    start, end = payload.get('issued_at'), payload.get('expires_at')
    if not all(type(x) in (int, float) and math.isfinite(x) for x in (start, end)):
        raise ValueError('Invalid authorization time')
    if not start <= now < end or end - start > limit:
        raise ValueError('Authorization expired or invalid')
    return end


class DurableRetrieval:
    def __init__(self, receiver, admin_public, agent_public, nonce_db):
        if not isinstance(receiver, AtomicReceiver):
            raise ValueError('Atomic receiver required')
        self.receiver = receiver
        self.resource = receiver.identity.resource_id
        self.admin_public = admin_public
        self.fingerprint = digest(agent_public.public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        self.path = '/stage/' + self.resource.removesuffix('_SERVICE').lower() + '/recover-reference'
        self.verifier = ResourceRequestVerifier(agent_public, nonce_db, self.resource)

    def _checkpoint(self, phase):
        """No-op fault injection hook; never exposed to a caller."""

    def recover(self, body, headers):
        # Exact method, endpoint, resource, principal and bytes are covered by V2.
        if not isinstance(body, bytes) or len(body) > 16384:
            raise ValueError('Invalid recovery request')
        valid, _ = self.verifier.verify('POST', self.path, body, headers)
        if not valid:
            raise ValueError('Invalid recovery proof')
        try:
            request = json.loads(body)
            if set(request) != {'ticket', 'grant'} or canonical(request) != body:
                raise ValueError('Invalid recovery request')
            ticket, grant = request['ticket'], request['grant']
            claims = signed_payload(ticket, self.admin_public)
            permission = signed_payload(grant, self.admin_public)
            expected = {'protocol':'OPAQRA-STAGED-V1', 'principal':'AGENT001',
                        'department':'Engineering','operation':'prepare_bonus_notifications',
                        'bonus_percent':10, 'agent_key_fingerprint':self.fingerprint}
            if any(claims.get(k) != v for k,v in expected.items()):
                raise ValueError('Ticket policy mismatch')
            workflow = claims['workflow_id']
            if not isinstance(workflow, str) or not workflow:
                raise ValueError('Invalid workflow')
            ticket_hash = digest(canonical(ticket))
            scope = {'protocol':PROTOCOL, 'workflow_id':workflow, 'ticket_hash':ticket_hash,
                     'principal':'AGENT001', 'resource':self.resource,
                     'predecessor':self.receiver.sender, 'predecessor_status':'COMPLETED'}
            if set(permission) != set(scope) | {'reference_hash','issued_at','expires_at'} or any(permission[k] != v for k,v in scope.items()):
                raise ValueError('Recovery grant scope mismatch')
            old_hash = permission['reference_hash']
            if not isinstance(old_hash,str) or len(old_hash)!=64 or any(c not in '0123456789abcdef' for c in old_hash):
                raise ValueError('Invalid reference digest')
        except (KeyError, TypeError, AttributeError):
            raise ValueError('Malformed recovery authorization') from None
        with closing(self.receiver._connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            now = time.time()
            ticket_end = valid_interval(claims, now, 300)
            valid_interval(permission, now, 60)
            row = conn.execute('''SELECT s.expires_at FROM stages s JOIN atomic_handoffs h
                ON h.workflow_id=s.workflow_id WHERE s.workflow_id=? AND s.reference_hash=?
                AND s.ticket_hash=? AND s.principal=? AND s.status='READY' AND h.sender=?
                AND NOT EXISTS (SELECT 1 FROM bound_admissions a WHERE a.workflow_id=s.workflow_id)
                AND NOT EXISTS (SELECT 1 FROM outbox o WHERE o.workflow_id=s.workflow_id)''',
                (workflow,old_hash,ticket_hash,'AGENT001',self.receiver.sender)).fetchone()
            if row is None or not now < row[0] <= ticket_end:
                raise ValueError('Stage not eligible for recovery')
            stored = conn.execute('SELECT nonce, ciphertext FROM retained_reference WHERE workflow_id=?', (workflow,)).fetchone()
            if stored is None:
                raise ValueError('Missing retained reference')
            aad = canonical([self.resource, workflow, ticket_hash, 'AGENT001', old_hash])
            try:
                reference = AESGCM(self.receiver.retention_key).decrypt(stored[0], stored[1], aad).decode('ascii')
            except (InvalidTag, ValueError):
                raise ValueError('Invalid retained reference') from None
            if digest(reference.encode()) != old_hash:
                raise ValueError('Reference digest mismatch')
            self._checkpoint('before_commit')
        self._checkpoint('after_commit')
        return reference
