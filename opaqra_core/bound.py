
import sqlite3
from contextlib import closing
import hashlib
import json
import time


class DisclosureGuard:

    def __init__(self, db_path):

        self.db_path = str(db_path)

        with closing(sqlite3.connect(self.db_path)) as conn, conn:

            conn.execute("""
                CREATE TABLE IF NOT EXISTS disclosure_ledger (
                    scope_id TEXT PRIMARY KEY,
                    principal_id TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    field TEXT NOT NULL,
                    used_budget INTEGER NOT NULL,
                    updated_at REAL NOT NULL
                )
            """)

    def _scope_id(
        self,
        principal_id,
        resource_id,
        record_id,
        field
    ):

        scope = json.dumps(
            [
                principal_id,
                resource_id,
                record_id,
                field
            ],
            separators=(",", ":")
        )

        return hashlib.sha256(
            scope.encode("utf-8")
        ).hexdigest()

    def authorize(
        self,
        principal_id,
        resource_id,
        record_id,
        field,
        budget=3,
        cost=1
    ):

        if type(budget) is not int or budget < 1:
            raise ValueError("Invalid disclosure budget")

        if type(cost) is not int or cost < 1:
            raise ValueError("Invalid disclosure cost")

        scope_id = self._scope_id(
            principal_id,
            resource_id,
            record_id,
            field
        )

        with closing(sqlite3.connect(
            self.db_path,
            timeout=10
        )) as conn, conn:

            # Prevent concurrent budget bypass
            conn.execute("BEGIN IMMEDIATE")

            row = conn.execute(
                """
                SELECT used_budget
                FROM disclosure_ledger
                WHERE scope_id = ?
                """,
                (scope_id,)
            ).fetchone()

            used = row[0] if row else 0

            if used + cost > budget:

                return {
                    "authorized": False,
                    "reason": "Disclosure budget exhausted",
                    "used_budget": used,
                    "remaining_budget": max(
                        0, budget - used
                    )
                }

            updated = used + cost

            conn.execute(
                """
                INSERT INTO disclosure_ledger
                VALUES (?, ?, ?, ?, ?, ?, ?)

                ON CONFLICT(scope_id)
                DO UPDATE SET
                    used_budget = excluded.used_budget,
                    updated_at = excluded.updated_at
                """,
                (
                    scope_id,
                    principal_id,
                    resource_id,
                    record_id,
                    field,
                    updated,
                    time.time()
                )
            )

            return {
                "authorized": True,
                "reason": "Disclosure permitted",
                "used_budget": updated,
                "remaining_budget": budget - updated
            }
