
import secrets
import tempfile

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from opaqra_core.bound import DisclosureGuard


print("=" * 60)
print("OPAQRA BOUND - DISCLOSURE CONTROL LAB")
print("=" * 60)


with tempfile.TemporaryDirectory() as directory:

    db_path = Path(directory) / "disclosure.db"

    guard = DisclosureGuard(db_path)

    scope = {
        "principal_id": "AGENT001",
        "resource_id": "HR_SERVICE",
        "record_id": "EMP001",
        "field": "salary"
    }

    references = set()


    print("\n[TEST 1 - ROTATING REFERENCES]")

    for i in range(1, 6):

        reference = "opq_" + secrets.token_urlsafe(32)

        references.add(reference)

        result = guard.authorize(
            **scope,
            budget=3
        )

        print(f"\nOperation {i}")
        print("Reference:", reference[:16] + "...")
        print("Authorized:", result["authorized"])
        print("Used budget:", result["used_budget"])
        print("Remaining:", result["remaining_budget"])

        assert result["authorized"] == (i <= 3)

    assert len(references) == 5

    print("\nTEST PASSED")


    print("\n[TEST 2 - PERSISTENT DISCLOSURE STATE]")

    restarted_guard = DisclosureGuard(db_path)

    result = restarted_guard.authorize(
        **scope,
        budget=3
    )

    print(result)

    assert result["authorized"] is False

    print("TEST PASSED")


    print("\n[TEST 3 - DIFFERENT RECORD]")

    other_record = {
        **scope,
        "record_id": "EMP002"
    }

    result = guard.authorize(
        **other_record,
        budget=3
    )

    print(result)

    assert result["authorized"] is True

    print("TEST PASSED")


    print("\n[TEST 4 - DIFFERENT PROTECTED FIELD]")

    other_field = {
        **scope,
        "field": "performance"
    }

    result = guard.authorize(
        **other_field,
        budget=3
    )

    print(result)

    assert result["authorized"] is True

    print("TEST PASSED")


    print("\n[TEST 5 - CONCURRENT REQUESTS]")

    concurrent_scope = {
        **scope,
        "record_id": "EMP003"
    }

    def concurrent_request(_):

        return guard.authorize(
            **concurrent_scope,
            budget=3
        )["authorized"]

    with ThreadPoolExecutor(max_workers=10) as pool:

        results = list(
            pool.map(concurrent_request, range(10))
        )

    accepted = sum(results)
    rejected = len(results) - accepted

    print("Concurrent requests:", len(results))
    print("Accepted:", accepted)
    print("Rejected:", rejected)

    assert accepted == 3
    assert rejected == 7

    print("TEST PASSED")


    print("\n[TEST 6 - INVALID DISCLOSURE COST]")

    try:

        guard.authorize(
            **scope,
            budget=3,
            cost=-1
        )

    except ValueError:

        print("Negative disclosure cost rejected")

    else:

        raise AssertionError(
            "Invalid cost was accepted"
        )

    print("TEST PASSED")


print("\n" + "=" * 60)
print("ALL 6 DISCLOSURE CONTROL TESTS PASSED")
print("=" * 60)
