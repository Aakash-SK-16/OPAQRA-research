
import json
import time
import sqlite3

from contextlib import closing

from opaqra_core.stage_registry import StageRegistry


class BudgetExceeded(ValueError):
    pass


class BoundedStageRegistry(StageRegistry):

    POLICY = {
        "HR_SERVICE": "identify_eligible",
        "PAYROLL_SERVICE": "calculate_bonus",
        "NOTIFICATION_SERVICE": "prepare_notifications"
    }

    LIMIT = 3
    WINDOW_SECONDS = 300

    def __init__(self, db_path, resource):

        if resource not in self.POLICY:
            raise ValueError("Unknown resource")

        super().__init__(db_path)

        self.resource = resource
        self.action = self.POLICY[resource]

        with closing(sqlite3.connect(self.db_path)) as conn:

            with conn:

                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS bound_admissions (
                        workflow_id TEXT PRIMARY KEY,
                        principal TEXT NOT NULL,
                        resource TEXT NOT NULL,
                        action TEXT NOT NULL,
                        admitted_at REAL NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS bound_scope
                    ON bound_admissions (
                        principal,
                        resource,
                        action,
                        admitted_at
                    );
                """)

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

                conn.execute("BEGIN IMMEDIATE")

                now = time.time()

                row = conn.execute("""
                    SELECT workflow_id
                    FROM stages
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
                    now
                )).fetchone()

                if row is None:

                    raise ValueError(
                        "Invalid, expired or consumed reference"
                    )

                used = conn.execute("""
                    SELECT COUNT(*)
                    FROM bound_admissions
                    WHERE principal = ?
                      AND resource = ?
                      AND action = ?
                      AND admitted_at > ?
                """, (
                    principal,
                    self.resource,
                    self.action,
                    now - self.WINDOW_SECONDS
                )).fetchone()[0]

                if used >= self.LIMIT:

                    raise BudgetExceeded(
                        "Resource operation budget exhausted"
                    )

                conn.execute("""
                    INSERT INTO bound_admissions
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    workflow_id,
                    principal,
                    self.resource,
                    self.action,
                    now
                ))

                result = conn.execute("""
                    UPDATE stages
                    SET status = 'PROCESSING'
                    WHERE workflow_id = ?
                      AND status = 'READY'
                """, (workflow_id,))

                if result.rowcount != 1:

                    raise ValueError(
                        "Invalid stage transition"
                    )

                payload = conn.execute("""
                    SELECT payload
                    FROM stages
                    WHERE workflow_id = ?
                """, (workflow_id,)).fetchone()[0]

                return json.loads(payload)

    def budget_status(self, principal):

        with closing(sqlite3.connect(
            self.db_path
        )) as conn:

            used = conn.execute("""
                SELECT COUNT(*)
                FROM bound_admissions
                WHERE principal = ?
                  AND resource = ?
                  AND action = ?
                  AND admitted_at > ?
            """, (
                principal,
                self.resource,
                self.action,
                time.time() - self.WINDOW_SECONDS
            )).fetchone()[0]

        return {
            "resource": self.resource,
            "limit": self.LIMIT,
            "used": used,
            "remaining": max(0, self.LIMIT - used),
            "window_seconds": self.WINDOW_SECONDS
        }
