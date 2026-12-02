
import time
import secrets
import hashlib
import sqlite3

from contextlib import closing


class DistributedFlux:

    STAGES = {
        "HR": (
            "HR_SERVICE",
            "identify_eligible",
            "PAYROLL"
        ),
        "PAYROLL": (
            "PAYROLL_SERVICE",
            "calculate_bonus",
            "NOTIFICATION"
        ),
        "NOTIFICATION": (
            "NOTIFICATION_SERVICE",
            "prepare_notifications",
            "COMPLETED"
        )
    }

    def __init__(self, db_path):

        self.db_path = str(db_path)

        with closing(sqlite3.connect(self.db_path)) as conn:

            with conn:

                conn.execute("""
                    CREATE TABLE IF NOT EXISTS
                    distributed_references (
                        token_hash TEXT PRIMARY KEY,
                        workflow_id TEXT NOT NULL,
                        principal TEXT NOT NULL,
                        ticket_hash TEXT NOT NULL,
                        stage TEXT NOT NULL,
                        resource TEXT NOT NULL,
                        action TEXT NOT NULL,
                        expires_at REAL NOT NULL,
                        authorization_expiry REAL NOT NULL,
                        consumed INTEGER NOT NULL DEFAULT 0,

                        UNIQUE(workflow_id, stage)
                    )
                """)

    def digest(self, reference):

        return hashlib.sha256(
            reference.encode("utf-8")
        ).hexdigest()

    def _issue(
        self,
        conn,
        workflow_id,
        principal,
        ticket_hash,
        stage,
        authorization_expiry
    ):

        resource, action, _ = self.STAGES[stage]

        expires_at = min(
            time.time() + 120,
            authorization_expiry
        )

        if expires_at <= time.time():

            raise ValueError(
                "Workflow authorization expired"
            )

        reference = (
            "opq_stage_"
            + secrets.token_urlsafe(32)
        )

        conn.execute("""
            INSERT INTO distributed_references
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        """, (
            self.digest(reference),
            workflow_id,
            principal,
            ticket_hash,
            stage,
            resource,
            action,
            expires_at,
            authorization_expiry
        ))

        return {
            "reference": reference,
            "stage": stage,
            "resource": resource,
            "next_action": action
        }

    def start(
        self,
        workflow_id,
        principal,
        ticket_hash,
        authorization_expiry
    ):

        try:

            with closing(sqlite3.connect(
                self.db_path,
                timeout=10
            )) as conn:

                with conn:

                    return self._issue(
                        conn,
                        workflow_id,
                        principal,
                        ticket_hash,
                        "HR",
                        authorization_expiry
                    )

        except sqlite3.IntegrityError:

            raise ValueError(
                "Workflow already initialized"
            ) from None

    def advance(
        self,
        reference,
        workflow_id,
        principal,
        ticket_hash,
        resource,
        action
    ):

        with closing(sqlite3.connect(
            self.db_path,
            timeout=10
        )) as conn:

            conn.row_factory = sqlite3.Row

            with conn:

                conn.execute("BEGIN IMMEDIATE")

                row = conn.execute("""
                    SELECT *
                    FROM distributed_references
                    WHERE token_hash = ?
                """, (
                    self.digest(reference),
                )).fetchone()

                if row is None or row["consumed"]:

                    raise ValueError(
                        "Invalid or consumed reference"
                    )

                expected = {
                    "workflow_id": workflow_id,
                    "principal": principal,
                    "ticket_hash": ticket_hash,
                    "resource": resource,
                    "action": action
                }

                for key, value in expected.items():

                    if row[key] != value:

                        raise ValueError(
                            f"Reference {key} mismatch"
                        )

                if time.time() >= row["expires_at"]:

                    raise ValueError(
                        "Stage reference expired"
                    )

                if time.time() >= row["authorization_expiry"]:

                    raise ValueError(
                        "Workflow authorization expired"
                    )

                conn.execute("""
                    UPDATE distributed_references
                    SET consumed = 1
                    WHERE token_hash = ?
                """, (
                    self.digest(reference),
                ))

                next_stage = self.STAGES[
                    row["stage"]
                ][2]

                if next_stage == "COMPLETED":

                    return {
                        "stage": "COMPLETED",
                        "reference_status": "consumed"
                    }

                return self._issue(
                    conn,
                    workflow_id,
                    principal,
                    ticket_hash,
                    next_stage,
                    row["authorization_expiry"]
                )
