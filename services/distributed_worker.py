
import os
import sqlite3

from pathlib import Path
from contextlib import closing


ROLE = os.environ["OPAQRA_ROLE"]

DATABASE = Path("/resource/private.db")


ALLOWED_FIELDS = {

    "hr": {
        "employee_id",
        "department",
        "eligible"
    },

    "payroll": {
        "employee_id",
        "salary"
    },

    "notification": {
        "employee_id",
        "name",
        "email"
    }

}


def connect():

    return sqlite3.connect(
        f"file:{DATABASE}?mode=ro",
        uri=True
    )


def identify_eligible_employees():

    with closing(connect()) as conn:

        rows = conn.execute(
            """
            SELECT employee_id
            FROM employees
            WHERE department = ?
              AND eligible = 1
            """,
            ("Engineering",)
        ).fetchall()

    return [row[0] for row in rows]


def calculate_bonus(employee_id):

    with closing(connect()) as conn:

        row = conn.execute(
            """
            SELECT salary
            FROM employees
            WHERE employee_id = ?
            """,
            (employee_id,)
        ).fetchone()

    if row is None:

        raise ValueError("Record unavailable")

    # 10% of salary, represented in paise
    return row[0] * 10


def prepare_notification(employee_id, bonus_paise):

    with closing(connect()) as conn:

        row = conn.execute(
            """
            SELECT name, email
            FROM employees
            WHERE employee_id = ?
            """,
            (employee_id,)
        ).fetchone()

    if row is None:

        raise ValueError("Recipient unavailable")

    name, email = row

    return {
        "recipient": email,
        "message": (
            f"Dear {name}, your approved bonus "
            f"is INR {bonus_paise / 100:.2f}."
        )
    }


def verify_isolation():

    assert DATABASE.is_file()

    with closing(connect()) as conn:

        columns = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(employees)"
            )
        }

    assert columns == ALLOWED_FIELDS[ROLE]

    assert not Path(
        "/app/datasets/enterprise.db"
    ).exists()

    assert not Path(
        "/app/.opaqra_lab/agent_private.pem"
    ).exists()

    assert not Path(
        "/var/run/docker.sock"
    ).exists()

    print("Resource:", ROLE)
    print("Accessible fields:", sorted(columns))
    print("Original enterprise database: Unavailable")
    print("Agent private key: Unavailable")
    print("Docker socket: Unavailable")
    print("Schema isolation: VERIFIED")

    # Verify only the assigned resource computation

    if ROLE == "hr":

        result = identify_eligible_employees()

        assert sorted(result) == [
            "EMP001", "EMP003"
        ]

        print("Eligibility computation: PASSED")

    elif ROLE == "payroll":

        assert calculate_bonus("EMP001") == 850000
        assert calculate_bonus("EMP003") == 950000

        print("Bonus computation: PASSED")

    elif ROLE == "notification":

        result = prepare_notification(
            "EMP001",
            850000
        )

        assert "@" in result["recipient"]
        assert "8500.00" in result["message"]

        print("Notification preparation: PASSED")

    print("RESOURCE CHECKS PASSED")


if __name__ == "__main__":

    verify_isolation()
