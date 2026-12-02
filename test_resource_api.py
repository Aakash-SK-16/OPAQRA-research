
import json
from pathlib import Path

import requests


BASE_URL = "http://127.0.0.1:8001"

LAB = Path(__file__).resolve().parent / ".opaqra_lab"

capabilities = json.loads(
    (LAB / "capabilities.json").read_text()
)


def request_body(capability):

    return {
        "employee_id": capability["payload"]["employee_id"],
        "operation_id": capability["payload"]["operation_id"],
        "capability": capability
    }


def post(endpoint, body, expected):

    response = requests.post(
        BASE_URL + endpoint,
        json=body,
        timeout=10
    )

    print("HTTP Status:", response.status_code)
    print("Response:", response.json())

    assert response.status_code == expected

    return response.json()


print("=" * 60)
print("OPAQRA CORE - RESOURCE EXECUTION LAB")
print("=" * 60)


print("\n[SERVER CONNECTION]")

response = requests.get(BASE_URL, timeout=10)
response.raise_for_status()

print(response.json())


print("\n[TEST 1 - AUTHORIZED REFERENCE GENERATION]")

body1 = request_body(capabilities[0])

result1 = post("/references", body1, 200)

ref1 = result1["reference"]


print("\n[TEST 2 - PROTECTED COMPUTATION]")

execution1 = {
    **body1,
    "reference": ref1
}

result = post("/execute", execution1, 200)

assert result["eligible"] is True
assert "salary" not in result


print("\n[TEST 3 - REFERENCE REPLAY]")

post("/execute", execution1, 403)


print("\n[TEST 4 - CAPABILITY REPLAY]")

post("/references", body1, 409)


print("\n[TEST 5 - NEW OPERATION, SAME EMPLOYEE]")

body2 = request_body(capabilities[1])

result2 = post("/references", body2, 200)

ref2 = result2["reference"]

assert ref1 != ref2

print("Reference rotation verified:", ref1 != ref2)


print("\n[TEST 6 - CROSS-CAPABILITY REFERENCE MISUSE]")

body3 = request_body(capabilities[2])

post(
    "/execute",
    {
        **body3,
        "reference": ref2
    },
    403
)


print("\n[TEST 7 - VALID SECOND COMPUTATION]")

post(
    "/execute",
    {
        **body2,
        "reference": ref2
    },
    200
)


print("\n[TEST 8 - UNAUTHORIZED EMPLOYEE]")

post(
    "/references",
    {
        **body3,
        "employee_id": "EMP002"
    },
    403
)


print("\n[FINAL RESOURCE STATUS]")

response = requests.get(BASE_URL, timeout=10)

print(response.json())

assert response.json()["active_references"] == 0


print("\n" + "=" * 60)
print("ALL 8 RESOURCE EXECUTION TESTS PASSED")
print("=" * 60)
