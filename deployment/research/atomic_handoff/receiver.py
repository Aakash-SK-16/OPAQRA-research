"""Research-only atomic recipient; never point at a legacy/live database."""
import math
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from opaqra_core.stage_bound import BoundedStageRegistry
from opaqra_core.handoff import HandoffEngine

POLICY = {'PAYROLL_SERVICE': ('HR_SERVICE', 'calculate_bonus'),
          'NOTIFICATION_SERVICE': ('PAYROLL_SERVICE', 'prepare_notifications')}

class AtomicReceiver:
    @classmethod
    def create(cls, path, identity, sender_public_key):
        """Explicit provisioning only; refuses existing files, even empty ones."""
        if identity.resource_id not in POLICY:
            raise ValueError('Unknown recipient')
        path = Path(path).resolve()
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        BoundedStageRegistry(path, identity.resource_id)
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute('CREATE TABLE atomic_receiver (resource TEXT PRIMARY KEY)')
            conn.execute('INSERT INTO atomic_receiver VALUES (?)', (identity.resource_id,))
            conn.execute('''CREATE TABLE atomic_handoffs (
                sender TEXT NOT NULL, handoff_id TEXT NOT NULL,
                workflow_id TEXT UNIQUE NOT NULL REFERENCES stages(workflow_id),
                consumed_at REAL NOT NULL, PRIMARY KEY(sender,handoff_id))''')
        return cls(path, identity, sender_public_key)

    def __init__(self, path, identity, sender_public_key):
        self.path = Path(path).resolve()
        self.identity = identity
        self.sender, self.action = POLICY[identity.resource_id]
        self.sender_public_key = sender_public_key
        # Use the actual core authentication routine without invoking legacy replay storage.
        self.engine = object.__new__(HandoffEngine)
        self.engine.identity = identity
        # Do not initialize/repair missing DB on open.
        with closing(self._connect()) as conn:
            if conn.execute('SELECT resource FROM atomic_receiver').fetchall() != [(identity.resource_id,)]:
                raise ValueError('Receiver identity mismatch')
            for table in ('atomic_handoffs', 'stages', 'bound_admissions', 'outbox'):
                conn.execute(f'SELECT * FROM {table} LIMIT 0')
        # Core registry methods already operate on this provisioned schema.
        self.registry = object.__new__(BoundedStageRegistry)
        self.registry.db_path = str(self.path)
        self.registry.resource = identity.resource_id
        self.registry.action = self.action

    def _connect(self):
        conn = sqlite3.connect(self.path.as_uri()+'?mode=rw', uri=True, timeout=10)
        try:
            conn.execute('PRAGMA foreign_keys=ON')
            conn.execute('PRAGMA synchronous=FULL')
            if conn.execute('PRAGMA journal_mode').fetchone()[0].lower() != 'delete':
                raise ValueError('Unexpected journal mode')
            return conn
        except BaseException:
            conn.close()
            raise

    def _checkpoint(self, phase):
        """No-op; overridden only by disposable fault-injection tests."""

    def receive(self, envelope, workflow_id, ticket_hash, principal, ticket_expiry):
        """Caller MUST already validate administrator ticket and bind its claims.
        This interface does not implement ticket authorization or agent authentication.
        Sender key must be pinned by trusted recipient provisioning.
        """
        if not all(isinstance(x,str) and x for x in (workflow_id,ticket_hash,principal)):
            raise ValueError('Invalid authorization scope')
        if not isinstance(ticket_expiry,(int,float)) or not math.isfinite(ticket_expiry):
            raise ValueError('Invalid ticket expiry')
        header, payload = self.engine._authenticate(
            envelope, self.sender_public_key, self.sender, workflow_id, self.action)
        if not isinstance(payload,dict) or not isinstance(header.get('handoff_id'),str) or not header['handoff_id']:
            raise ValueError('Invalid handoff claims')
        try:
            with closing(self._connect()) as conn:
                with conn:
                    conn.execute('BEGIN IMMEDIATE')
                    now = time.time()
                    issued, expires = header['issued_at'], header['expires_at']
                    if not all(isinstance(v,(float,int)) and math.isfinite(v) for v in (issued,expires)) or not issued <= now < min(expires,ticket_expiry):
                        raise ValueError('Handoff or ticket expired')
                    # Deferred FK permits recording replay before issuing the stage in the same transaction.
                    conn.execute('PRAGMA defer_foreign_keys=ON')
                    conn.execute('INSERT INTO atomic_handoffs VALUES (?,?,?,?)',
                                 (self.sender,header['handoff_id'],workflow_id,now))
                    self._checkpoint('after_replay_insert')
                    reference = self.registry._issue_in_transaction(
                        conn,workflow_id,ticket_hash,principal,payload,ticket_expiry)
                    self._checkpoint('after_stage_insert')
                self._checkpoint('after_commit')
        except sqlite3.IntegrityError:
            raise ValueError('Duplicate handoff or stage conflict') from None
        return reference
