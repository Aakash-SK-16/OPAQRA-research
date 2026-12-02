
import json
import sqlite3
import tempfile

from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor

from services.workflow_service import EnterpriseWorkflow


def expect_rejection(function, expected):

    try:

        function()

    except ValueError as error:

        print("Rejected:", error)

        assert expected in str(error)

    else:

        raise AssertionError(
            "Invalid operation was accepted"
        )


def check_response(result):

    prohibited = {
        "employee_id",
        "name",
        "salary",
        "email",
        "bonus_paise",
        "workflow_id",
        "protected_state",
        "message"
    }

    assert not prohibited.intersection(result)


print("=" * 60)
print("OPAQRA FLOW - PROTECTED WORKFLOW LAB")
print("=" * 60)


with tempfile.TemporaryDirectory() as directory:

    db_path = Path(directory) / "workflow.db"

    workflow = EnterpriseWorkflow(db_path)

    principal = "AGENT001"


    print("\n[TEST 1 - HR ELIGIBILITY]")

    result1 = workflow.identify_eligible_employees(
        principal
    )

    check_response(result1)

    ref1 = result1["reference"]

    print(json.dumps(result1, indent=2))

    print("TEST PASSED")


    print("\n[TEST 2 - INVALID STAGE TRANSITION]")

    expect_rejection(
        lambda: workflow.prepare_notifications(
            ref1,
            principal
        ),
        "Invalid workflow transition"
    )

    print("TEST PASSED")


    print("\n[TEST 3 - WRONG PRINCIPAL]")

    expect_rejection(
        lambda: workflow.calculate_bonus(
            ref1,
            "AGENT002"
        ),
        "Workflow principal mismatch"
    )

    print("TEST PASSED")


    print("\n[TEST 4 - PAYROLL COMPUTATION]")

    result2 = workflow.calculate_bonus(
        ref1,
        principal
    )

    check_response(result2)

    ref2 = result2["reference"]

    assert ref1 != ref2

    print(json.dumps(result2, indent=2))

    print("Reference rotated:", ref1 != ref2)

    print("TEST PASSED")


    print("\n[TEST 5 - OLD REFERENCE REPLAY]")

    expect_rejection(
        lambda: workflow.calculate_bonus(
            ref1,
            principal
        ),
        "Invalid or consumed workflow reference"
    )

    print("TEST PASSED")


    print("\n[TEST 6 - WORKFLOW STATE REOPENED]")

    restarted_workflow = EnterpriseWorkflow(
        db_path
    )

    result3 = restarted_workflow.prepare_notifications(
        ref2,
        principal
    )

    check_response(result3)

    ref3 = result3["reference"]

    assert len({ref1, ref2, ref3}) == 3

    print(json.dumps(result3, indent=2))

    print("Persistent workflow continuity verified")

    print("TEST PASSED")


    print("\n[TEST 7 - WORKFLOW COMPLETION]")

    result4 = restarted_workflow.complete_workflow(
        ref3,
        principal
    )

    check_response(result4)

    assert result4["stage"] == "COMPLETED"

    print(json.dumps(result4, indent=2))

    expect_rejection(
        lambda: restarted_workflow.complete_workflow(
            ref3,
            principal
        ),
        "Invalid or consumed workflow reference"
    )

    print("TEST PASSED")


    print("\n[TEST 8 - INTERNAL OUTBOX VERIFICATION]")

    with closing(sqlite3.connect(db_path)) as conn:

        notifications = conn.execute(
            """
            SELECT employee_id,
                   recipient,
                   message,
                   status
            FROM notification_outbox
            ORDER BY employee_id
            """
        ).fetchall()

        assert len(notifications) == 2

        assert notifications[0][0] == "EMP001"
        assert notifications[1][0] == "EMP003"

        assert "8500.00" in notifications[0][2]
        assert "9500.00" in notifications[1][2]

        assert all(
            row[3] == "PENDING"
            for row in notifications
        )

        state = conn.execute(
            """
            SELECT protected_state
            FROM workflows
            WHERE stage = 'COMPLETED'
            """
        ).fetchone()

        assert state[0] == "[]"

    print("Notifications prepared:", len(notifications))
    print("Bonus calculation verified: True")
    print("Confidential workflow state cleared: True")
    print("TEST PASSED")


    print("\n[TEST 9 - CONCURRENT REFERENCE CONSUMPTION]")

    result = workflow.identify_eligible_employees(
        principal
    )

    concurrent_ref = result["reference"]

    def attempt(_):

        try:

            workflow.calculate_bonus(
                concurrent_ref,
                principal
            )

            return True

        except ValueError:

            return False

    with ThreadPoolExecutor(max_workers=10) as pool:

        results = list(
            pool.map(attempt, range(10))
        )

    assert sum(results) == 1

    print("Concurrent requests:", len(results))
    print("Accepted:", sum(results))
    print("Rejected:", len(results) - sum(results))

    print("TEST PASSED")


    print("\n[TEST 10 - WORKFLOW EXPIRATION]")

    result = workflow.identify_eligible_employees(
        principal
    )

    expired_ref = result["reference"]

    with closing(sqlite3.connect(db_path)) as conn:

        with conn:

            conn.execute(
                """
                UPDATE workflows
                SET expires_at = 0
                WHERE token_hash = ?
                """,
                (
                    workflow.engine._hash(expired_ref),
                )
            )

    expect_rejection(
        lambda: workflow.calculate_bonus(
            expired_ref,
            principal
        ),
        "Workflow reference expired"
    )

    print("TEST PASSED")


print("\n" + "=" * 60)
print("ALL 10 WORKFLOW CONTINUITY TESTS PASSED")
print("=" * 60)
