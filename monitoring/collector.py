
import json
import time
import subprocess

from pathlib import Path
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parent.parent

OUTPUT = (
    ROOT / "deployment/telemetry/snapshot.json"
)

COMPOSE = [
    "docker", "compose",
    "-p", "opaqra-distributed",
    "-f", str(ROOT / "compose.distributed.yml")
]

ROLES = [
    "hr",
    "payroll",
    "notification"
]


RESOURCE_QUERY = """
import os
import json
import sqlite3

role = os.environ["OPAQRA_ROLE"]

conn = sqlite3.connect(
    "file:/state/operations.db?mode=ro",
    uri=True
)

operations = dict(
    conn.execute(
        '''
        SELECT status, COUNT(*)
        FROM operations
        GROUP BY status
        '''
    ).fetchall()
)

result = {
    "resource": role,
    "status": "online",
    "completed_workflows":
        operations.get("COMPLETED", 0),
    "processing_workflows":
        operations.get("PROCESSING", 0)
}

if role == "notification":

    result["pending_notifications"] = (
        conn.execute(
            '''
            SELECT COUNT(*)
            FROM outbox
            WHERE status = 'PENDING'
            '''
        ).fetchone()[0]
    )

conn.close()

print(json.dumps(result))
"""


REFERENCE_QUERY = """
import json
import sqlite3

conn = sqlite3.connect(
    "file:/state/workflow_references.db?mode=ro",
    uri=True
)

issued = conn.execute(
    "SELECT COUNT(*) FROM workflow_references"
).fetchone()[0]

consumed = conn.execute(
    '''
    SELECT COUNT(*)
    FROM workflow_references
    WHERE consumed = 1
    '''
).fetchone()[0]

print(json.dumps({
    "issued_references": issued,
    "consumed_references": consumed
}))

conn.close()
"""


def query_resource(role, code):

    try:

        result = subprocess.run(
            COMPOSE + [
                "exec",
                "-T",
                role,
                "python",
                "-c",
                code
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True
        )

        return json.loads(result.stdout)

    except (
        subprocess.SubprocessError,
        ValueError,
        OSError
    ):

        return None


def collect():

    started = time.perf_counter()

    resources = []

    for role in ROLES:

        result = query_resource(
            role,
            RESOURCE_QUERY
        )

        if result is None:

            result = {
                "resource": role,
                "status": "unavailable"
            }

        resources.append(result)

    references = query_resource(
        "hr",
        REFERENCE_QUERY
    )

    online = sum(
        item["status"] == "online"
        for item in resources
    )

    snapshot = {
        "project": "OPAQRA",
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),
        "resources": resources,
        "summary": {
            "total_resources": len(ROLES),
            "online_resources": online
        },
        "references": references
    }

    snapshot["collection_time_ms"] = round(
        (
            time.perf_counter() - started
        ) * 1000,
        3
    )

    return snapshot


def save_snapshot(snapshot):

    temporary = OUTPUT.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(snapshot, indent=2)
    )

    temporary.chmod(0o600)

    temporary.replace(OUTPUT)


if __name__ == "__main__":

    print("=" * 55)
    print("OPAQRA LENS - TELEMETRY COLLECTOR")
    print("=" * 55)

    try:

        while True:

            snapshot = collect()

            save_snapshot(snapshot)

            print(
                snapshot["timestamp"],
                "| Online:",
                snapshot["summary"]["online_resources"],
                "/",
                snapshot["summary"]["total_resources"],
                "| Collection:",
                snapshot["collection_time_ms"],
                "ms",
                flush=True
            )

            time.sleep(5)

    except KeyboardInterrupt:

        print("\nTelemetry collector stopped.")
