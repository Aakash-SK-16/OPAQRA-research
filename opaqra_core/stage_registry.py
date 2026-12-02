
import json
import time
import secrets
import hashlib
import sqlite3

from contextlib import closing


class StageRegistry:

    def __init__(self, db_path):

        self.db_path = str(db_path)

        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS stages (
                        workflow_id TEXT PRIMARY KEY,
                        reference_hash TEXT UNIQUE NOT NULL,
                        ticket_hash TEXT NOT NULL,
                        principal TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        expires_at REAL NOT NULL,
                        status TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS outbox (
                        workflow_id TEXT NOT NULL,
                        employee_id TEXT NOT NULL,
                        recipient TEXT NOT NULL,
                        message TEXT NOT NULL,
                        status TEXT NOT NULL,
                        PRIMARY KEY (
                            workflow_id,
                            employee_id
                        )
                    );
                """)

    @staticmethod
    def digest(reference):

        return hashlib.sha256(
            reference.encode("utf-8")
        ).hexdigest()

    def _issue_in_transaction(self, conn, workflow_id, ticket_hash,
                              principal, payload, expiry):
        reference = "opq_stage_" + secrets.token_urlsafe(32)
        expires_at = min(time.time() + 120, expiry)
        if expires_at <= time.time():
            raise ValueError("Authorization expired")
        conn.execute("""
            INSERT INTO stages
            VALUES (?, ?, ?, ?, ?, ?, 'READY')
        """, (
            workflow_id, self.digest(reference), ticket_hash,
            principal, json.dumps(payload), expires_at
        ))
        return reference

    def issue(self, workflow_id, ticket_hash,
              principal, payload, expiry):
        try:
            with closing(sqlite3.connect(self.db_path, timeout=10)) as conn:
                with conn:
                    reference = self._issue_in_transaction(
                        conn, workflow_id, ticket_hash,
                        principal, payload, expiry
                    )
        except sqlite3.IntegrityError:
            raise ValueError("Stage already initialized") from None
        return reference

    def consume(self, reference, workflow_id,
                ticket_hash, principal):

        with closing(sqlite3.connect(
            self.db_path,
            timeout=10
        )) as conn:

            with conn:

                conn.execute("BEGIN IMMEDIATE")

                row = conn.execute("""
                    SELECT payload FROM stages
                    WHERE workflow_id = ?
                      AND reference_hash = ?
                      AND ticket_hash = ?
                      AND principal = ?
                      AND expires_at > ?
                      AND status = 'READY'
                """, (
                    workflow_id,
                    self.digest(reference),
                    ticket_hash,
                    principal,
                    time.time()
                )).fetchone()

                if row is None:

                    raise ValueError(
                        "Invalid, expired or consumed reference"
                    )

                conn.execute("""
                    UPDATE stages
                    SET status = 'PROCESSING'
                    WHERE workflow_id = ?
                """, (workflow_id,))

                return json.loads(row[0])

    def complete(self, workflow_id, notifications=None):

        with closing(sqlite3.connect(
            self.db_path,
            timeout=10
        )) as conn:

            with conn:

                result = conn.execute("""
                    UPDATE stages
                    SET status = 'COMPLETED',
                        payload = '{}'
                    WHERE workflow_id = ?
                      AND status = 'PROCESSING'
                """, (workflow_id,))

                if result.rowcount != 1:

                    raise ValueError(
                        "Invalid completion state"
                    )

                for item in notifications or []:

                    conn.execute("""
                        INSERT INTO outbox
                        VALUES (?, ?, ?, ?, 'PENDING')
                    """, (
                        workflow_id,
                        item["employee_id"],
                        item["recipient"],
                        item["message"]
                    ))

    def fail(self, workflow_id):

        with closing(sqlite3.connect(
            self.db_path
        )) as conn:

            with conn:

                conn.execute("""
                    UPDATE stages
                    SET status = 'UNCONFIRMED'
                    WHERE workflow_id = ?
                      AND status = 'PROCESSING'
                """, (workflow_id,))
