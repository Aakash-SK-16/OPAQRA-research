
import json
import time
import uuid
import secrets
import hashlib
import sqlite3

from contextlib import closing


class WorkflowEngine:

    def __init__(self, db_path):

        self.db_path = str(db_path)

        with closing(sqlite3.connect(self.db_path)) as conn:

            conn.executescript("""
                CREATE TABLE IF NOT EXISTS workflows (
                    workflow_id TEXT PRIMARY KEY,
                    principal_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    token_hash TEXT UNIQUE NOT NULL,
                    protected_state TEXT NOT NULL,
                    expires_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notification_outbox (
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

    def _new_reference(self):

        return "opq_flow_" + secrets.token_urlsafe(32)

    def _hash(self, reference):

        return hashlib.sha256(
            reference.encode("utf-8")
        ).hexdigest()

    def start(self, principal_id, records):

        workflow_id = str(uuid.uuid4())

        reference = self._new_reference()

        with closing(sqlite3.connect(self.db_path)) as conn:

            with conn:

                conn.execute(
                    """
                    INSERT INTO workflows
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        workflow_id,
                        principal_id,
                        "HR_COMPLETED",
                        self._hash(reference),
                        json.dumps(records),
                        time.time() + 300
                    )
                )

        return {
            "reference": reference,
            "stage": "HR_COMPLETED",
            "next_action": "calculate_bonus"
        }

    def advance(
        self,
        reference,
        principal_id,
        action
    ):

        with closing(sqlite3.connect(
            self.db_path,
            timeout=10
        )) as conn:

            with conn:

                conn.execute("BEGIN IMMEDIATE")

                row = conn.execute(
                    """
                    SELECT workflow_id,
                           principal_id,
                           stage,
                           protected_state,
                           expires_at
                    FROM workflows
                    WHERE token_hash = ?
                    """,
                    (self._hash(reference),)
                ).fetchone()

                if row is None:

                    raise ValueError(
                        "Invalid or consumed workflow reference"
                    )

                workflow_id = row[0]
                owner = row[1]
                stage = row[2]
                records = json.loads(row[3])
                expires_at = row[4]

                if owner != principal_id:

                    raise ValueError(
                        "Workflow principal mismatch"
                    )

                if time.time() >= expires_at:

                    raise ValueError(
                        "Workflow reference expired"
                    )

                if (
                    stage == "HR_COMPLETED"
                    and action == "calculate_bonus"
                ):

                    for employee in records:

                        # Fixed 10% bonus policy
                        employee["bonus_paise"] = (
                            employee["salary"] * 10
                        )

                    next_stage = "PAYROLL_COMPLETED"
                    next_action = "prepare_notifications"

                elif (
                    stage == "PAYROLL_COMPLETED"
                    and action == "prepare_notifications"
                ):

                    for employee in records:

                        bonus = employee["bonus_paise"] / 100

                        message = (
                            f"Dear {employee['name']}, "
                            f"your approved bonus is "
                            f"INR {bonus:.2f}."
                        )

                        conn.execute(
                            """
                            INSERT INTO notification_outbox
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (
                                workflow_id,
                                employee["employee_id"],
                                employee["email"],
                                message,
                                "PENDING"
                            )
                        )

                    next_stage = "NOTIFICATIONS_PREPARED"
                    next_action = "complete_workflow"

                    # Remove confidential workflow state
                    # after preparing notifications
                    records = []

                elif (
                    stage == "NOTIFICATIONS_PREPARED"
                    and action == "complete_workflow"
                ):

                    conn.execute(
                        """
                        UPDATE workflows
                        SET stage = ?,
                            token_hash = ?,
                            protected_state = ?
                        WHERE workflow_id = ?
                        """,
                        (
                            "COMPLETED",
                            self._hash(
                                self._new_reference()
                            ),
                            "[]",
                            workflow_id
                        )
                    )

                    return {
                        "stage": "COMPLETED",
                        "status": "success",
                        "notifications": "prepared"
                    }

                else:

                    raise ValueError(
                        "Invalid workflow transition"
                    )

                new_reference = self._new_reference()

                conn.execute(
                    """
                    UPDATE workflows
                    SET stage = ?,
                        token_hash = ?,
                        protected_state = ?
                    WHERE workflow_id = ?
                    """,
                    (
                        next_stage,
                        self._hash(new_reference),
                        json.dumps(records),
                        workflow_id
                    )
                )

                return {
                    "reference": new_reference,
                    "stage": next_stage,
                    "next_action": next_action
                }
