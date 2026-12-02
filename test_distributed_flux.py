
import time
import uuid
import sqlite3
import tempfile
import hashlib

from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor

from opaqra_core.distributed_flux import DistributedFlux


def reject(function, expected):

    try:

        function()

    except ValueError as error:

        assert expected in str(error)
        print("Rejected:", error)

    else:

        raise AssertionError(
            "Unauthorized transition accepted"
        )


def passed():

    print("TEST PASSED")


print("=" * 60)
print("OPAQRA - DISTRIBUTED FLUX LAB")
print("=" * 60)


with tempfile.TemporaryDirectory() as directory:

    path = Path(directory) / "flux.db"

    flux = DistributedFlux(path)

    workflow_id = str(uuid.uuid4())
    principal = "AGENT001"

    ticket_hash = hashlib.sha256(
        b"synthetic-test-authorization"
    ).hexdigest()

    expiry = time.time() + 300


    def start(engine=flux, wid=workflow_id):

        return engine.start(
            wid,
            principal,
            ticket_hash,
            expiry
        )


    def advance(
        reference,
        resource="HR_SERVICE",
        action="identify_eligible",
        owner=principal,
        wid=workflow_id,
        digest=ticket_hash,
        engine=flux
    ):

        return engine.advance(
            reference,
            wid,
            owner,
            digest,
            resource,
            action
        )


    print("\n[TEST 1 - INITIAL REFERENCE]")

    hr = start()
    ref1 = hr["reference"]

    assert hr["stage"] == "HR"

    print("Stage:", hr["stage"])
    print("Reference:", ref1[:25] + "...")
    passed()


    print("\n[TEST 2 - DUPLICATE INITIALIZATION]")

    reject(
        lambda: start(),
        "already initialized"
    )

    passed()


    print("\n[TEST 3 - WRONG PRINCIPAL]")

    reject(
        lambda: advance(
            ref1,
            owner="AGENT002"
        ),
        "principal mismatch"
    )

    passed()


    print("\n[TEST 4 - WRONG WORKFLOW]")

    reject(
        lambda: advance(
            ref1,
            wid="OTHER_WORKFLOW"
        ),
        "workflow_id mismatch"
    )

    passed()


    print("\n[TEST 5 - WRONG AUTHORIZATION]")

    reject(
        lambda: advance(
            ref1,
            digest="INVALID_TICKET"
        ),
        "ticket_hash mismatch"
    )

    passed()


    print("\n[TEST 6 - WRONG RESOURCE]")

    reject(
        lambda: advance(
            ref1,
            resource="PAYROLL_SERVICE"
        ),
        "resource mismatch"
    )

    passed()


    print("\n[TEST 7 - WRONG ACTION]")

    reject(
        lambda: advance(
            ref1,
            action="get_raw_salary"
        ),
        "action mismatch"
    )

    passed()


    print("\n[TEST 8 - HR TO PAYROLL ROTATION]")

    payroll = advance(ref1)

    ref2 = payroll["reference"]

    assert ref1 != ref2
    assert payroll["stage"] == "PAYROLL"

    print("Old reference:", ref1[:25] + "...")
    print("New reference:", ref2[:25] + "...")
    print("Reference rotated: True")

    passed()


    print("\n[TEST 9 - PREVIOUS REFERENCE REPLAY]")

    reject(
        lambda: advance(ref1),
        "Invalid or consumed reference"
    )

    passed()


    print("\n[TEST 10 - PERSISTENT WORKFLOW ROTATION]")

    reopened = DistributedFlux(path)

    notification = advance(
        ref2,
        resource="PAYROLL_SERVICE",
        action="calculate_bonus",
        engine=reopened
    )

    ref3 = notification["reference"]

    assert notification["stage"] == "NOTIFICATION"

    assert len({
        ref1,
        ref2,
        ref3
    }) == 3

    print("Unique references: 3")
    print("Persistent continuity: Verified")

    passed()


    print("\n[TEST 11 - TERMINAL STATE]")

    completed = advance(
        ref3,
        resource="NOTIFICATION_SERVICE",
        action="prepare_notifications"
    )

    assert completed["stage"] == "COMPLETED"
    assert "reference" not in completed

    reject(
        lambda: advance(
            ref3,
            resource="NOTIFICATION_SERVICE",
            action="prepare_notifications"
        ),
        "Invalid or consumed reference"
    )

    print("Final reference consumed.")
    print("No additional reference issued.")

    passed()


    print("\n[TEST 12 - EXPIRED REFERENCE]")

    expired_id = str(uuid.uuid4())

    expired = start(
        wid=expired_id
    )["reference"]

    with closing(sqlite3.connect(path)) as conn:

        with conn:

            conn.execute("""
                UPDATE distributed_references
                SET expires_at = 0
                WHERE token_hash = ?
            """, (
                flux.digest(expired),
            ))

    reject(
        lambda: advance(
            expired,
            wid=expired_id
        ),
        "Stage reference expired"
    )

    passed()


    print("\n[TEST 13 - CONCURRENT ROTATION]")

    concurrent_id = str(uuid.uuid4())

    concurrent_ref = start(
        wid=concurrent_id
    )["reference"]

    def attempt(_):

        try:

            advance(
                concurrent_ref,
                wid=concurrent_id
            )

            return True

        except ValueError as error:

            assert (
                "Invalid or consumed reference"
                in str(error)
            )

            return False

    with ThreadPoolExecutor(max_workers=10) as pool:

        results = list(
            pool.map(attempt, range(10))
        )

    assert sum(results) == 1

    print("Concurrent attempts:", len(results))
    print("Accepted:", sum(results))
    print("Rejected:", len(results) - sum(results))

    passed()


    print("\n[TEST 14 - FINAL WORKFLOW LEDGER]")

    with closing(sqlite3.connect(path)) as conn:

        rows = conn.execute("""
            SELECT stage, resource, consumed
            FROM distributed_references
            WHERE workflow_id = ?
            ORDER BY rowid
        """, (
            workflow_id,
        )).fetchall()

    assert rows == [
        ("HR", "HR_SERVICE", 1),
        ("PAYROLL", "PAYROLL_SERVICE", 1),
        ("NOTIFICATION", "NOTIFICATION_SERVICE", 1)
    ]

    for row in rows:

        print(row)

    passed()


print("\n" + "=" * 60)
print("ALL 14 DISTRIBUTED FLUX TESTS PASSED")
print("=" * 60)
