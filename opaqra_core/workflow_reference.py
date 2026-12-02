
import time
import secrets
import hashlib
import sqlite3

from contextlib import closing


class WorkflowReferenceRegistry:

    def __init__(self, db_path):

        self.db_path = str(db_path)

        with closing(sqlite3.connect(self.db_path)) as conn:

            with conn:

                conn.execute("""
                    CREATE TABLE IF NOT EXISTS
                    workflow_references (
                        workflow_id TEXT PRIMARY KEY,
                        token_hash TEXT UNIQUE NOT NULL,
                        ticket_hash TEXT NOT NULL,
                        principal TEXT NOT NULL,
                        expires_at REAL NOT NULL,
                        consumed INTEGER NOT NULL
                    )
                """)

    def digest(self, value):

        return hashlib.sha256(
            value.encode("utf-8")
        ).hexdigest()

    def issue(
        self,
        workflow_id,
        ticket_hash,
        principal,
        authorization_expiry
    ):

        reference = (
            "opq_workflow_"
            + secrets.token_urlsafe(32)
        )

        expires_at = min(
            time.time() + 120,
            authorization_expiry
        )

        if expires_at <= time.time():

            raise ValueError(
                "Authorization expired"
            )

        try:

            with closing(sqlite3.connect(
                self.db_path,
                timeout=10
            )) as conn:

                with conn:

                    conn.execute(
                        """
                        INSERT INTO workflow_references
                        VALUES (?, ?, ?, ?, ?, 0)
                        """,
                        (
                            workflow_id,
                            self.digest(reference),
                            ticket_hash,
                            principal,
                            expires_at
                        )
                    )

        except sqlite3.IntegrityError:

            raise ValueError(
                "Workflow reference already issued"
            ) from None

        return {
            "reference": reference,
            "next_action": "execute_workflow"
        }

    def consume(
        self,
        reference,
        workflow_id,
        ticket_hash,
        principal
    ):

        with closing(sqlite3.connect(
            self.db_path,
            timeout=10
        )) as conn:

            with conn:

                result = conn.execute(
                    """
                    UPDATE workflow_references

                    SET consumed = 1

                    WHERE token_hash = ?
                      AND workflow_id = ?
                      AND ticket_hash = ?
                      AND principal = ?
                      AND expires_at > ?
                      AND consumed = 0
                    """,
                    (
                        self.digest(reference),
                        workflow_id,
                        ticket_hash,
                        principal,
                        time.time()
                    )
                )

                if result.rowcount != 1:

                    raise ValueError(
                        "Invalid or consumed workflow reference"
                    )

        return True
