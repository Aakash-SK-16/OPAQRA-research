
import time
import uuid
import tempfile

from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from opaqra_core.stage_bound import (
    BoundedStageRegistry,
    BudgetExceeded
)


def prepare(engine, principal="AGENT001"):

    workflow_id = str(uuid.uuid4())

    ticket_hash = uuid.uuid4().hex

    reference = engine.issue(
        workflow_id,
        ticket_hash,
        principal,
        {"synthetic": True},
        time.time() + 300
    )

    return (
        reference,
        workflow_id,
        ticket_hash,
        principal
    )


def expect_budget_rejection(engine, args):

    try:
        engine.consume(*args)

    except BudgetExceeded:
        return True

    raise AssertionError(
        "Budget restriction bypassed"
    )


print("=" * 60)
print("OPAQRA - DISTRIBUTED BOUND LAB")
print("=" * 60)


with tempfile.TemporaryDirectory() as directory:

    root = Path(directory)

    engines = {}

    print("\n[TEST 1 - RESOURCE-LOCAL BUDGETS]")

    for resource in BoundedStageRegistry.POLICY:

        engine = BoundedStageRegistry(
            root / f"{resource}.db",
            resource
        )

        engines[resource] = engine

        for _ in range(3):

            args = prepare(engine)
            result = engine.consume(*args)

            assert result == {"synthetic": True}

            engine.complete(args[1])

        status = engine.budget_status("AGENT001")

        assert status["used"] == 3
        assert status["remaining"] == 0

        print(resource, status)

    print("TEST PASSED")


    print("\n[TEST 2 - FRESH TICKET BYPASS]")

    for resource, engine in engines.items():

        fresh = prepare(engine)

        assert expect_budget_rejection(
            engine,
            fresh
        )

        print(resource, "Fresh ticket rejected")

    print("TEST PASSED")


    print("\n[TEST 3 - PERSISTENT BUDGET]")

    reopened = BoundedStageRegistry(
        root / "HR_SERVICE.db",
        "HR_SERVICE"
    )

    assert reopened.budget_status(
        "AGENT001"
    )["used"] == 3

    assert expect_budget_rejection(
        reopened,
        prepare(reopened)
    )

    print("Budget preserved after registry reopening")
    print("TEST PASSED")


    print("\n[TEST 4 - PRINCIPAL SEPARATION]")

    args = prepare(reopened, "AGENT002")

    reopened.consume(*args)
    reopened.complete(args[1])

    assert reopened.budget_status(
        "AGENT002"
    )["used"] == 1

    assert reopened.budget_status(
        "AGENT001"
    )["used"] == 3

    print("Independent principal budgets verified")
    print("TEST PASSED")


    print("\n[TEST 5 - INVALID REFERENCE NOT CHARGED]")

    args = prepare(reopened, "AGENT003")

    invalid = (
        "invalid-reference",
        *args[1:]
    )

    try:

        reopened.consume(*invalid)

    except BudgetExceeded:

        raise AssertionError(
            "Invalid reference reached budget policy"
        )

    except ValueError:
        pass

    else:

        raise AssertionError(
            "Invalid reference accepted"
        )

    assert reopened.budget_status(
        "AGENT003"
    )["used"] == 0

    print("No budget charge for invalid reference")
    print("TEST PASSED")


    print("\n[TEST 6 - REPLAY NOT DOUBLE CHARGED]")

    args = prepare(reopened, "AGENT004")

    reopened.consume(*args)
    reopened.complete(args[1])

    try:

        reopened.consume(*args)

    except ValueError:
        pass

    else:

        raise AssertionError("Replay accepted")

    assert reopened.budget_status(
        "AGENT004"
    )["used"] == 1

    print("Reference replay did not consume another unit")
    print("TEST PASSED")


    print("\n[TEST 7 - CONCURRENT BUDGET ENFORCEMENT]")

    concurrent = BoundedStageRegistry(
        root / "concurrent.db",
        "PAYROLL_SERVICE"
    )

    attempts = [
        prepare(concurrent)
        for _ in range(10)
    ]

    def execute(args):

        try:

            concurrent.consume(*args)
            concurrent.complete(args[1])

            return True

        except BudgetExceeded:

            return False

    with ThreadPoolExecutor(max_workers=10) as pool:

        results = list(
            pool.map(execute, attempts)
        )

    assert sum(results) == 3

    assert concurrent.budget_status(
        "AGENT001"
    )["used"] == 3

    print("Attempts:", len(results))
    print("Accepted:", sum(results))
    print("Rejected:", len(results) - sum(results))
    print("TEST PASSED")


    print("\n[TEST 8 - ROLLING WINDOW RECOVERY]")

    future = time.time() + 301

    with patch(
        "opaqra_core.stage_bound.time.time",
        return_value=future
    ):

        status = reopened.budget_status("AGENT001")

        assert status["remaining"] == 3

        args = prepare(reopened)

        reopened.consume(*args)
        reopened.complete(args[1])

        assert reopened.budget_status(
            "AGENT001"
        )["used"] == 1

    print("Budget recovered after policy window")
    print("TEST PASSED")


    print("\n[TEST 9 - FAILED OPERATION ACCOUNTING]")

    failure = BoundedStageRegistry(
        root / "failure.db",
        "NOTIFICATION_SERVICE"
    )

    args = prepare(failure)

    failure.consume(*args)
    failure.fail(args[1])

    assert failure.budget_status(
        "AGENT001"
    )["used"] == 1

    print("Failed computation retains admission charge")
    print("TEST PASSED")


print("\n" + "=" * 60)
print("ALL 9 DISTRIBUTED BOUND TESTS PASSED")
print("=" * 60)
