
import sqlite3

from pathlib import Path
from contextlib import closing


ROOT = Path(__file__).resolve().parent.parent

SOURCE = ROOT / "datasets/enterprise.db"
TARGET = ROOT / "deployment/flow-data"

TARGET.mkdir(exist_ok=True)
TARGET.chmod(0o700)


databases = {
    "hr.db": (
        """
        CREATE TABLE employees (
            employee_id TEXT PRIMARY KEY,
            department TEXT NOT NULL,
            eligible INTEGER NOT NULL
        )
        """,
        """
        SELECT employee_id,
               department,
               CASE
                   WHEN salary > 80000 THEN 1
                   ELSE 0
               END
        FROM employees
        """,
        "INSERT INTO employees VALUES (?, ?, ?)"
    ),

    "payroll.db": (
        """
        CREATE TABLE employees (
            employee_id TEXT PRIMARY KEY,
            salary INTEGER NOT NULL
        )
        """,
        """
        SELECT employee_id, salary
        FROM employees
        """,
        "INSERT INTO employees VALUES (?, ?)"
    ),

    "notification.db": (
        """
        CREATE TABLE employees (
            employee_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL
        )
        """,
        """
        SELECT employee_id, name, email
        FROM employees
        """,
        "INSERT INTO employees VALUES (?, ?, ?)"
    )
}


if not SOURCE.is_file():
    raise SystemExit("Source database not found")


for filename in databases:

    if (TARGET / filename).exists():

        raise SystemExit(
            f"{filename} already exists. "
            "Existing data will not be overwritten."
        )


print("=" * 55)
print("OPAQRA - RESOURCE COMPARTMENTALIZATION")
print("=" * 55)


with closing(sqlite3.connect(
    f"file:{SOURCE}?mode=ro",
    uri=True
)) as source:

    for filename, config in databases.items():

        schema, query, insert = config

        records = source.execute(query).fetchall()

        path = TARGET / filename

        with closing(sqlite3.connect(path)) as target:

            with target:

                target.execute(schema)
                target.executemany(insert, records)

            columns = [
                row[1]
                for row in target.execute(
                    "PRAGMA table_info(employees)"
                )
            ]

        path.chmod(0o600)

        print(f"\n[{filename}]")
        print("Records:", len(records))
        print("Fields:", ", ".join(columns))
        print("Status: Created")


print("\nOriginal enterprise database preserved.")
print("ALL RESOURCE DATABASES CREATED")
