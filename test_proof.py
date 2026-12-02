
import json
from pathlib import Path

import requests

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)

from sdk.secure_client import SecureOpaqraClient
from opaqra_core.proof import RequestSigner, canonical


LAB = Path(".opaqra_lab")
BASE = "http://127.0.0.1:8001"

capabilities = json.loads(
    (LAB / "capabilities.json").read_text()
)

capability = capabilities[0]
client = SecureOpaqraClient(capability)

body = canonical({
    "employee_id": client.employee_id,
    "operation_id": client.operation_id,
    "capability": capability
})


def test(title, body, headers, expected):

    print("\n[" + title + "]")

    response = requests.post(
        BASE + "/references",
        data=body,
        headers=headers,
        timeout=10
    )

    print("HTTP:", response.status_code)

    result = response.json()

    if "reference" in result:
        display = dict(result)
        display["reference"] = (
            result["reference"][:16] + "..."
        )
        print(display)
    else:
        print(result)

    assert response.status_code == expected

    print("TEST PASSED")

    return result


print("=" * 55)
print("OPAQRA - PROOF OF POSSESSION LAB")
print("=" * 55)


# 1. Stolen capability without agent signature

test(
    "STOLEN CAPABILITY",
    body,
    {"Content-Type": "application/json"},
    401
)


# 2. Attacker signs with an unregistered key

attacker = RequestSigner(
    Ed25519PrivateKey.generate()
)

test(
    "UNTRUSTED AGENT KEY",
    body,
    attacker.sign("POST", "/references", body),
    401
)


# 3. Modify a signed request

headers = client.signer.sign(
    "POST",
    "/references",
    body
)

modified = json.loads(body)
modified["employee_id"] = "EMP002"

test(
    "MODIFIED SIGNED REQUEST",
    canonical(modified),
    headers,
    401
)


# 4. Legitimate signed request

headers = client.signer.sign(
    "POST",
    "/references",
    body
)

result = test(
    "VALID AGENT REQUEST",
    body,
    headers,
    200
)


# 5. Replay exactly the same signed request

test(
    "SIGNED REQUEST REPLAY",
    body,
    headers,
    401
)


# 6. Authorized protected computation

print("\n[PROTECTED COMPUTATION]")

result = client.execute(
    result["reference"]
)

print(result)

assert result["eligible"] is True
assert "salary" not in result

print("TEST PASSED")

print("\nALL 6 PROOF OF POSSESSION TESTS PASSED")
