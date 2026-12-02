
import json
import time

from pathlib import Path

import requests

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)

from opaqra_core.proof import (
    RequestSigner,
    canonical
)

from sdk.workflow_client import WorkflowClient


ticket = json.loads(
    Path(
        ".opaqra_lab/workflow_ticket.json"
    ).read_text()
)

client = WorkflowClient(ticket)

BASE = client.base_url
PATH = "/workflow/references"

body = canonical({
    "ticket": ticket
})


def check(title, actual, expected, result):

    print(f"\n[{title}]")
    print("HTTP:", actual)

    display = dict(result)

    if "reference" in display:

        display["reference"] = (
            display["reference"][:25] + "..."
        )

    print("Response:", display)

    assert actual == expected

    print("TEST PASSED")


print("=" * 60)
print("OPAQRA - AUTHENTICATED DISTRIBUTED WORKFLOW")
print("=" * 60)


# Test 1: Legacy endpoint must be unavailable.

response = requests.post(
    BASE + "/start",
    json={"ticket": ticket},
    timeout=10
)

check(
    "LEGACY ENDPOINT BYPASS",
    response.status_code,
    404,
    response.json()
)


# Test 2: Stolen ticket without proof.

response = requests.post(
    BASE + PATH,
    data=body,
    headers={
        "Content-Type": "application/json"
    },
    timeout=10
)

check(
    "STOLEN WORKFLOW TICKET",
    response.status_code,
    401,
    response.json()
)


# Test 3: Incorrect agent signing key.

attacker = RequestSigner(
    Ed25519PrivateKey.generate()
)

response = requests.post(
    BASE + PATH,
    data=body,
    headers=attacker.sign(
        "POST",
        PATH,
        body
    ),
    timeout=10
)

check(
    "UNTRUSTED AGENT IDENTITY",
    response.status_code,
    401,
    response.json()
)


# Test 4: Authorized reference creation.

headers = client.signer.sign(
    "POST",
    PATH,
    body
)

started = time.perf_counter()

response = requests.post(
    BASE + PATH,
    data=body,
    headers=headers,
    timeout=10
)

result = response.json()

check(
    "AUTHORIZED REFERENCE GENERATION",
    response.status_code,
    200,
    result
)

reference = result["reference"]


# Test 5: Identical signed HTTP request replay.

response = requests.post(
    BASE + PATH,
    data=body,
    headers=headers,
    timeout=10
)

check(
    "SIGNED REQUEST REPLAY",
    response.status_code,
    401,
    response.json()
)


# Test 6: Request another reference for same ticket.

status, result = client.request_reference()

check(
    "DUPLICATE REFERENCE ISSUANCE",
    status,
    409,
    result
)


# Test 7: Invalid workflow reference.

status, result = client.execute(
    "opq_workflow_invalid"
)

check(
    "INVALID WORKFLOW REFERENCE",
    status,
    403,
    result
)


# Test 8: Complete authorized workflow.

execution_start = time.perf_counter()

status, result = client.execute(reference)

execution_ms = (
    time.perf_counter() - execution_start
) * 1000

check(
    "AUTHORIZED DISTRIBUTED EXECUTION",
    status,
    200,
    result
)

assert result == {
    "status": "completed",
    "notifications": "prepared",
    "reference_status": "consumed"
}

print(
    "Execution latency:",
    round(execution_ms, 3),
    "ms"
)


# Test 9: Consumed reference replay.

status, result = client.execute(reference)

check(
    "CONSUMED WORKFLOW REFERENCE REPLAY",
    status,
    403,
    result
)


print("\n" + "=" * 60)
print("ALL 9 SECURE DISTRIBUTED TESTS PASSED")
print("=" * 60)
