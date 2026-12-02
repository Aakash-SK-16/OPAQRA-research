
import sqlite3

from pathlib import Path
from contextlib import closing

from opaqra_core.flow import WorkflowEngine


ROOT = Path(__file__).resolve().parent.parent

DB_PATH = ROOT / "datasets/enterprise.db"


class EnterpriseWorkflow:

    def __init__(self, state_path):

        self.engine = WorkflowEngine(state_path)

    def identify_eligible_employees(
        self,
        principal_id
    ):

        # Fixed administrator-approved HR policy
        with closing(sqlite3.connect(
            f"file:{DB_PATH}?mode=ro",
            uri=True
        )) as conn:

            conn.row_factory = sqlite3.Row

            employees = conn.execute(
                """
                SELECT employee_id,
                       name,
                       salary,
                       email
                FROM employees

                WHERE department = ?
                  AND salary > ?

                ORDER BY employee_id
                """,
                ("Engineering", 80000)
            ).fetchall()

        records = [
            dict(employee)
            for employee in employees
        ]

        return self.engine.start(
            principal_id,
            records
        )

    def calculate_bonus(
        self,
        reference,
        principal_id
    ):

        return self.engine.advance(
            reference,
            principal_id,
            "calculate_bonus"
        )

    def prepare_notifications(
        self,
        reference,
        principal_id
    ):

        return self.engine.advance(
            reference,
            principal_id,
            "prepare_notifications"
        )

    def complete_workflow(
        self,
        reference,
        principal_id
    ):

        return self.engine.advance(
            reference,
            principal_id,
            "complete_workflow"
        )
