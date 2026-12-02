import sqlite3

conn = sqlite3.connect("datasets/enterprise.db")
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS employees (
    employee_id TEXT PRIMARY KEY,
    name TEXT,
    department TEXT,
    salary INTEGER,
    email TEXT,
    performance INTEGER
)
""")

employees = [
    ("EMP001", "Rahul Kumar", "Engineering", 85000,
     "rahul@example.com", 94),

    ("EMP002", "Priya Sharma", "Finance", 72000,
     "priya@example.com", 88),

    ("EMP003", "Arjun Patel", "Engineering", 95000,
     "arjun@example.com", 96),

    ("EMP004", "Divya Rao", "HR", 65000,
     "divya@example.com", 85),

    ("EMP005", "Karthik Raj", "Engineering", 78000,
     "karthik@example.com", 91)
]

cursor.executemany("""
INSERT OR IGNORE INTO employees
VALUES (?, ?, ?, ?, ?, ?)
""", employees)

conn.commit()
conn.close()

print("Enterprise database created successfully!")
print("5 synthetic employee records added.")
