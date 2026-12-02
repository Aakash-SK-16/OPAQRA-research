
import time
import uuid
import hashlib
import sqlite3

from pathlib import Path
from contextlib import closing

from cryptography.hazmat.primitives import serialization

from opaqra_core.proof import canonical
from sdk.staged_client import StagedWorkflowClient


ROOT = Path(__file__).resolve().parent

KEYS = ROOT / "deployment/flow-keys"
STATE = ROOT / "deployment/stage-state"

ROLES = ["hr", "payroll", "notification"]

LIMIT = 3
WINDOW = 300


admin = serialization.load_pem_private_key(
    (KEYS / "admin/signing.pem").read_bytes(),
    password=None
)

fingerprint = hashlib.sha256(
    (KEYS / "public/agent_signing.pem").read_bytes()
).hexdigest()


def active_budget(role):

    database = STATE / role / "stages.db"

    with closing(sqlite3.connect(
        f"{database.as_uri()}?mode=ro",
        uri=True
    )) as conn:

        return conn.execute("""
            SELECT COUNT(*)
            FROM bound_admissions
            WHERE principal = ?
              AND resource = ?
              AND admitted_at > ?
        """, (
            "AGENT001",
            role.upper() + "_SERVICE",
            time.time() - WINDOW
        )).fetchone()[0]


def create_ticket():

    now = time.time()

    payload = {
        "protocol": "OPAQRA-STAGED-V1",
        "workflow_id": str(uuid.uuid4()),
        "principal": "AGENT001",
        "department": "Engineering",
        "operation": "prepare_bonus_notifications",
        "bonus_percent": 10,
        "agent_key_fingerprint": fingerprint,
        "issued_at": now,
        "expires_at": now + 300
    }

    return {
        "payload": payload,
        "signature": admin.sign(
            canonical(payload)
        ).hex()
    }


def show_budgets():

    for role in ROLES:

        used = active_budget(role)

        print(
            role.upper(),
            f"Used: {used}/{LIMIT}",
            f"Remaining: {max(0, LIMIT-used)}"
        )


def completed_workflow():

    client = StagedWorkflowClient(
        create_ticket()
    )

    status, hr = client.start()

    assert status == 200, (status, hr)

    status, payroll = client.execute_hr(
        hr["reference"]
    )

    assert status == 200, (status, payroll)

    status, notification = client.execute_payroll(
        payroll["reference"]
    )

    assert status == 200, (status, notification)

    status, result = client.execute_notification(
        notification["reference"]
    )

    assert status == 200, (status, result)
    assert result["stage"] == "COMPLETED"

    return True


print("=" * 60)
print("OPAQRA - LIVE DISTRIBUTED BOUND LAB")
print("=" * 60)


print("\n[INITIAL RESOURCE BUDGETS]")

show_budgets()


initial = {
    role: active_budget(role)
    for role in ROLES
}


if any(initial.values()):

    print("\nExisting active admissions detected.")
    print("Run again after the current budget window expires.")
    print("No operational records have been deleted.")

    raise SystemExit(1)


for attempt in range(1, 4):

    print(f"\n[WORKFLOW {attempt}]")

    started = time.perf_counter()

    assert completed_workflow()

    elapsed = (
        time.perf_counter() - started
    ) * 1000

    print("Fresh administrator ticket: ACCEPTED")
    print("Protected workflow: COMPLETED")
    print("Latency:", round(elapsed, 3), "ms")

    show_budgets()


print("\n[WORKFLOW 4 - BUDGET EXHAUSTION]")

client = StagedWorkflowClient(
    create_ticket()
)

status, result = client.start()

assert status == 200

print("Fresh ticket: ACCEPTED")
print("Fresh HR reference: ISSUED")

reference = result["reference"]

status, result = client.execute_hr(reference)

print("HR execution HTTP:", status)
print("Response:", result)

assert status == 429

assert result["detail"] == (
    "Resource operation budget exhausted"
)

print("Budget bypass attempt: BLOCKED")


print("\n[FINAL RESOURCE BUDGETS]")

show_budgets()


for role in ROLES:

    assert active_budget(role) == LIMIT


print("\n" + "=" * 60)
print("LIVE DISTRIBUTED BOUND TEST PASSED")
print("Successful workflows: 3")
print("Budget-blocked workflows: 1")
print("=" * 60)
