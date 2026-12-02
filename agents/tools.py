import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "datasets/enterprise.db"


def get_employee(employee_id: str) -> dict:
    """Retrieve employee details using an employee ID."""

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    record = conn.execute(
        "SELECT * FROM employees WHERE employee_id = ?",
        (employee_id,)
    ).fetchone()

    conn.close()

    if record:
        return dict(record)

    return {"error": "Employee not found"}


def get_department_employees(department: str) -> list:
    """Retrieve employees belonging to a department."""

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    records = conn.execute(
        """SELECT * FROM employees
           WHERE department = ? COLLATE NOCASE""",
        (department,)
    ).fetchall()

    conn.close()

    return [dict(record) for record in records]
