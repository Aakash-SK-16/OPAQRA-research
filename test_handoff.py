
import copy
import json
import time
import uuid
import tempfile

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from opaqra_core.handoff import (
    ResourceIdentity,
    HandoffEngine
)


def expect_rejection(function, expected):

    try:

        function()

    except ValueError as error:

        print("Rejected:", error)

        assert expected in str(error)

    else:

        raise AssertionError(
            "Invalid handoff was accepted"
        )


print("=" * 60)
print("OPAQRA - SECURE RESOURCE HANDOFF LAB")
print("=" * 60)


with tempfile.TemporaryDirectory() as directory:

    root = Path(directory)

    hr = ResourceIdentity("HR_SERVICE")

    payroll = ResourceIdentity(
        "PAYROLL_SERVICE"
    )

    notification = ResourceIdentity(
        "NOTIFICATION_SERVICE"
    )

    attacker = ResourceIdentity(
        "ATTACKER"
    )

    hr_engine = HandoffEngine(
        hr,
        root / "hr-replay.db"
    )

    payroll_engine = HandoffEngine(
        payroll,
        root / "payroll-replay.db"
    )

    notification_engine = HandoffEngine(
        notification,
        root / "notification-replay.db"
    )

    workflow_id = str(uuid.uuid4())

    employee_payload = {
        "employees": [
            "EMP001",
            "EMP003"
        ]
    }


    def create_handoff(ttl=120):

        return hr_engine.seal(
            recipient_id="PAYROLL_SERVICE",
            recipient_public_key=(
                payroll.encryption_public_key()
            ),
            workflow_id=workflow_id,
            action="calculate_bonus",
            payload=employee_payload,
            ttl=ttl
        )


    def receive(
        envelope,
        engine=payroll_engine,
        expected_workflow=workflow_id,
        expected_action="calculate_bonus"
    ):

        return engine.open(
            envelope=envelope,
            sender_public_key=(
                hr.signing_public_key()
            ),
            expected_sender="HR_SERVICE",
            expected_workflow=expected_workflow,
            expected_action=expected_action
        )


    print("\n[TEST 1 - ENCRYPTED HANDOFF]")

    handoff = create_handoff()

    serialized = json.dumps(handoff)

    assert "EMP001" not in serialized
    assert "EMP003" not in serialized

    print("Sender: HR_SERVICE")
    print("Recipient: PAYROLL_SERVICE")

    print(
        "Ciphertext:",
        handoff["ciphertext"][:48] + "..."
    )

    print("Plaintext employee IDs in envelope: No")
    print("TEST PASSED")


    print("\n[TEST 2 - WRONG RECIPIENT]")

    expect_rejection(
        lambda: receive(
            handoff,
            engine=notification_engine
        ),
        "Recipient mismatch"
    )

    print("TEST PASSED")


    print("\n[TEST 3 - CIPHERTEXT TAMPERING]")

    modified = copy.deepcopy(handoff)

    ciphertext = bytearray.fromhex(
        modified["ciphertext"]
    )

    ciphertext[0] ^= 1

    modified["ciphertext"] = ciphertext.hex()

    expect_rejection(
        lambda: receive(modified),
        "Invalid sender signature"
    )

    print("TEST PASSED")


    print("\n[TEST 4 - UNTRUSTED SENDER KEY]")

    attacker_engine = HandoffEngine(
        attacker,
        root / "attacker-replay.db"
    )

    forged = attacker_engine.seal(
        recipient_id="PAYROLL_SERVICE",
        recipient_public_key=(
            payroll.encryption_public_key()
        ),
        workflow_id=workflow_id,
        action="calculate_bonus",
        payload=employee_payload
    )

    expect_rejection(
        lambda: receive(forged),
        "Invalid sender signature"
    )

    print("TEST PASSED")


    print("\n[TEST 5 - CROSS-WORKFLOW MISUSE]")

    expect_rejection(
        lambda: receive(
            handoff,
            expected_workflow="OTHER_WORKFLOW"
        ),
        "Workflow mismatch"
    )

    print("TEST PASSED")


    print("\n[TEST 6 - UNAUTHORIZED ACTION]")

    expect_rejection(
        lambda: receive(
            handoff,
            expected_action="get_raw_salary"
        ),
        "Action mismatch"
    )

    print("TEST PASSED")


    print("\n[TEST 7 - VALID PAYROLL DECRYPTION]")

    result = receive(handoff)

    assert result == employee_payload

    print("Payload decrypted: True")
    print("Employee count:", len(result["employees"]))
    print("TEST PASSED")


    print("\n[TEST 8 - HANDOFF REPLAY]")

    expect_rejection(
        lambda: receive(handoff),
        "Handoff replay detected"
    )

    print("TEST PASSED")


    print("\n[TEST 9 - PERSISTENT REPLAY PROTECTION]")

    restarted_payroll = HandoffEngine(
        payroll,
        root / "payroll-replay.db"
    )

    expect_rejection(
        lambda: receive(
            handoff,
            engine=restarted_payroll
        ),
        "Handoff replay detected"
    )

    print("TEST PASSED")


    print("\n[TEST 10 - PAYROLL TO NOTIFICATION]")

    # Synthetic payload for protocol testing only.
    bonus_payload = {
        "bonuses": [
            {
                "employee_id": "EMP001",
                "bonus_paise": 850000
            },
            {
                "employee_id": "EMP003",
                "bonus_paise": 950000
            }
        ]
    }

    second_handoff = payroll_engine.seal(
        recipient_id="NOTIFICATION_SERVICE",
        recipient_public_key=(
            notification.encryption_public_key()
        ),
        workflow_id=workflow_id,
        action="prepare_notifications",
        payload=bonus_payload
    )

    result = notification_engine.open(
        envelope=second_handoff,
        sender_public_key=(
            payroll.signing_public_key()
        ),
        expected_sender="PAYROLL_SERVICE",
        expected_workflow=workflow_id,
        expected_action="prepare_notifications"
    )

    assert result == bonus_payload

    assert (
        handoff["header"]["handoff_id"]
        != second_handoff["header"]["handoff_id"]
    )

    print("Second encrypted handoff: Successful")
    print("Independent handoff ID: True")
    print("TEST PASSED")


    print("\n[TEST 11 - EXPIRED HANDOFF]")

    expired = create_handoff(ttl=1)

    time.sleep(1.1)

    expect_rejection(
        lambda: receive(expired),
        "Handoff expired"
    )

    print("TEST PASSED")


    print("\n[TEST 12 - CONCURRENT HANDOFF REPLAY]")

    concurrent_handoff = create_handoff()

    def attempt(_):

        try:

            receive(concurrent_handoff)

            return True

        except ValueError as error:

            assert "Handoff replay detected" in str(error)

            return False

    with ThreadPoolExecutor(max_workers=10) as pool:

        results = list(
            pool.map(attempt, range(10))
        )

    assert sum(results) == 1

    print("Concurrent attempts:", len(results))
    print("Accepted:", sum(results))
    print("Rejected:", len(results) - sum(results))

    print("TEST PASSED")


print("\n" + "=" * 60)
print("ALL 12 SECURE HANDOFF TESTS PASSED")
print("=" * 60)
