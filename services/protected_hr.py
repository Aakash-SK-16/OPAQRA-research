
import sqlite3
from pathlib import Path

from opaqra_core.flux import OpaqraFlux


DB_PATH = (
    Path(__file__).resolve().parent.parent
    / "datasets/enterprise.db"
)

flux = OpaqraFlux()


def create_salary_reference(employee_id, operation_id):

    with sqlite3.connect(DB_PATH) as conn:

        record = conn.execute(
            """
            SELECT employee_id
            FROM employees
            WHERE employee_id = ?
            """,
            (employee_id,)
        ).fetchone()

    if not record:
        return {"error": "Employee not found"}

    reference = flux.generate(
        record_id=employee_id,
        field="salary",
        operation_id=operation_id,
        allowed_function="check_bonus_eligibility",
        ttl=60
    )

    return {
        "reference": reference,
        "data_type": "protected_salary",
        "expires_in": 60
    }


def check_bonus_eligibility(reference, operation_id):

    try:

        entry = flux.consume(
            reference=reference,
            operation_id=operation_id,
            function="check_bonus_eligibility"
        )

        with sqlite3.connect(DB_PATH) as conn:

            record = conn.execute(
                """
                SELECT salary
                FROM employees
                WHERE employee_id = ?
                """,
                (entry["record_id"],)
            ).fetchone()

        if record is None:
            return {"error": "Record unavailable"}

        # Fixed demonstration business rule
        eligible = record[0] > 80000

        # Only the approved result leaves the service
        return {
            "eligible": eligible,
            "reference_status": "consumed",
            "raw_salary_disclosed": False
        }

    except ValueError as error:

        return {"error": str(error)}
