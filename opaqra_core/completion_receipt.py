"""Read-only, resource-signed evidence of a committed Notification stage."""
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from fastapi import HTTPException, Request
from cryptography.hazmat.primitives import serialization


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode('utf-8')


def digest(value):
    return hashlib.sha256(value).hexdigest()


def receipt(db, key, ticket, claims, reference):
    if not isinstance(reference, str) or not reference.startswith('opq_stage_') or len(reference) > 128:
        raise HTTPException(400, 'Invalid receipt request')
    with closing(sqlite3.connect(Path(db).resolve().as_uri() + '?mode=ro', uri=True, timeout=3)) as conn:
        conn.execute('PRAGMA query_only=ON')
        conn.execute('BEGIN')
        row = conn.execute('SELECT status FROM stages WHERE workflow_id=? AND principal=? AND ticket_hash=? AND reference_hash=?',
            (claims['workflow_id'], claims['principal'], digest(canonical(ticket)), digest(reference.encode()))).fetchone()
        if row is None or row[0] != 'COMPLETED':
            raise HTTPException(403, 'Completion not established')
        # COMPLETED and outbox creation are committed together by StageRegistry.complete.
        # Do not disclose the outbox contents, counts or employee identifiers.
        payload = {'protocol':'OPAQRA-COMPLETION-V1', 'resource':'NOTIFICATION_SERVICE',
                   'workflow_id':claims['workflow_id'], 'operation':'prepare_bonus_notifications',
                   'status':'completed', 'notifications':'prepared', 'reference_status':'consumed',
                   'ticket_hash':digest(canonical(ticket)), 'reference_hash':digest(reference.encode())}
        return {'payload':payload, 'signature':key.sign(canonical(payload)).hex()}


def install_completion_receipt(app, resource, state, require_proof, authorize):
    if resource != 'NOTIFICATION_SERVICE':
        return
    key = serialization.load_pem_private_key(Path('/keys/private/signing.pem').read_bytes(), password=None)
    @app.post('/stage/notification/receipt')
    async def get_completion_receipt(request: Request):
        await require_proof(request)
        try:
            data = await request.json()
            if not isinstance(data, dict) or set(data) != {'ticket','reference'} or not isinstance(data['ticket'], dict):
                raise ValueError()
        except (ValueError, TypeError):
            raise HTTPException(400, 'Invalid receipt request')
        claims = authorize(data['ticket'])
        try:
            return receipt(Path(state) / 'stages.db', key, data['ticket'], claims, data['reference'])
        except sqlite3.Error:
            raise HTTPException(503, 'Completion evidence unavailable')
