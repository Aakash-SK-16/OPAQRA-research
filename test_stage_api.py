
import json
import time
import uuid
import hashlib

from pathlib import Path

import requests

from cryptography.hazmat.primitives import serialization

from opaqra_core.proof import (
    StagedRequestSigner,
    canonical
)


ROOT = Path(__file__).resolve().parent

KEYS = ROOT / "deployment/flow-keys"

LAB = ROOT / ".opaqra_lab"


def load_private(path):

    return serialization.load_pem_private_key(
        path.read_bytes(),
        password=None
    )


admin = load_private(
    KEYS / "admin/signing.pem"
)

agent = load_private(
    LAB / "agent_private.pem"
)

signer = StagedRequestSigner(agent)

fingerprint = hashlib.sha256(
    (
        KEYS / "public/agent_signing.pem"
    ).read_bytes()
).hexdigest()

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

ticket = {
    "payload": payload,
    "signature": admin.sign(
        canonical(payload)
    ).hex()
}


def post(port, endpoint, reference=None,
         expected=200, signed=True):

    data = {"ticket": ticket}

    if reference is not None:
        data["reference"] = reference

    body = canonical(data)

    headers = (
        signer.sign("POST", endpoint, body)
        if signed
        else {"Content-Type": "application/json"}
    )

    started = time.perf_counter()

    response = requests.post(
        f"http://127.0.0.1:{port}{endpoint}",
        data=body,
        headers=headers,
        timeout=40,
        allow_redirects=False
    )

    elapsed = (
        time.perf_counter() - started
    ) * 1000

    result = response.json()

    display = dict(result)

    if "reference" in display:

        display["reference"] = (
            display["reference"][:25] + "..."
        )

    print("HTTP:", response.status_code)
    print("Response:", display)
    print("Latency:", round(elapsed, 3), "ms")

    assert response.status_code == expected

    prohibited = {
        "employee_id",
        "employees",
        "salary",
        "bonuses",
        "bonus_paise",
        "email",
        "recipient",
        "message",
        "protected_data",
        "workflow_id"
    }

    assert not prohibited.intersection(result)

    print("TEST PASSED")

    return result


print("=" * 60)
print("OPAQRA - RESOURCE-OWNED STAGE EXECUTION")
print("=" * 60)


print("\n[TEST 1 - UNSIGNED INITIALIZATION]")

post(
    8111,
    "/stage/hr/start",
    expected=401,
    signed=False
)


print("\n[TEST 2 - HR REFERENCE CREATION]")

hr = post(
    8111,
    "/stage/hr/start"
)

ref1 = hr["reference"]

assert hr["stage"] == "HR"


print("\n[TEST 3 - DUPLICATE INITIALIZATION]")

post(
    8111,
    "/stage/hr/start",
    expected=409
)


print("\n[TEST 4 - WRONG RESOURCE REFERENCE]")

post(
    8112,
    "/stage/payroll/execute",
    ref1,
    expected=403
)


print("\n[TEST 5 - ACTUAL HR COMPUTATION]")

payroll = post(
    8111,
    "/stage/hr/execute",
    ref1
)

ref2 = payroll["reference"]

assert payroll["stage"] == "PAYROLL"
assert ref1 != ref2


print("\n[TEST 6 - HR REFERENCE REPLAY]")

post(
    8111,
    "/stage/hr/execute",
    ref1,
    expected=403
)


print("\n[TEST 7 - ACTUAL PAYROLL COMPUTATION]")

notification = post(
    8112,
    "/stage/payroll/execute",
    ref2
)

ref3 = notification["reference"]

assert notification["stage"] == "NOTIFICATION"

assert len({
    ref1,
    ref2,
    ref3
}) == 3


print("\n[TEST 8 - PAYROLL REFERENCE REPLAY]")

post(
    8112,
    "/stage/payroll/execute",
    ref2,
    expected=403
)


print("\n[TEST 9 - ACTUAL NOTIFICATION PREPARATION]")

result = post(
    8113,
    "/stage/notification/execute",
    ref3
)

assert result["stage"] == "COMPLETED"
assert result["notifications"] == "prepared"
assert "reference" not in result


print("\n[TEST 10 - FINAL REFERENCE REPLAY]")

post(
    8113,
    "/stage/notification/execute",
    ref3,
    expected=403
)


print("\n" + "=" * 60)
print("Unique resource-owned references: 3")
print("ALL 10 STAGE API TESTS PASSED")
print("=" * 60)
