
import copy
import time
import uuid
import json

from opaqra_core.key import (
    CapabilityIssuer,
    CapabilityVerifier
)


print("=" * 60)
print("OPAQRA KEY - CRYPTOGRAPHIC EXECUTION LAB")
print("=" * 60)


# Trusted issuer
issuer = CapabilityIssuer()

# Protected resource receives only the public key
verifier = CapabilityVerifier(
    issuer.public_key()
)

operation_id = str(uuid.uuid4())

scope = {
    "agent_id": "AGENT001",
    "resource": "HR_SERVICE",
    "employee_id": "EMP001",
    "operation_id": operation_id
}

function = "check_bonus_eligibility"


# Issue an approved capability
capability = issuer.issue(
    **scope,
    allowed_function=function
)


print("\n[GENERATED CAPABILITY]")
print(json.dumps(capability, indent=2))


def run_test(title, token, expected, **changes):

    print(f"\n[{title}]")

    request = {
        **scope,
        "function": function
    }

    request.update(changes)

    result = verifier.verify(
        token,
        **request
    )

    print(result)

    assert result["authorized"] == expected

    print("TEST PASSED")


# Test 1: Valid authorization
run_test(
    "VALID CAPABILITY",
    capability,
    True
)


# Test 2: Unauthorized resource
run_test(
    "WRONG RESOURCE",
    capability,
    False,
    resource="FINANCE_SERVICE"
)


# Test 3: Unauthorized employee
run_test(
    "WRONG EMPLOYEE",
    capability,
    False,
    employee_id="EMP002"
)


# Test 4: Unauthorized operation
run_test(
    "WRONG OPERATION",
    capability,
    False,
    operation_id="UNAUTHORIZED_OPERATION"
)


# Test 5: Unauthorized function
run_test(
    "UNAUTHORIZED FUNCTION",
    capability,
    False,
    function="get_raw_salary"
)


# Test 6: Modified signed capability
tampered = copy.deepcopy(capability)

tampered["payload"]["allowed_function"] = (
    "get_raw_salary"
)

run_test(
    "TAMPERED CAPABILITY",
    tampered,
    False,
    function="get_raw_salary"
)


# Test 7: Forged capability signed by another key
untrusted_issuer = CapabilityIssuer()

forged = untrusted_issuer.issue(
    **scope,
    allowed_function=function
)

run_test(
    "UNTRUSTED SIGNING KEY",
    forged,
    False
)


# Test 8: Expired capability
short_lived = issuer.issue(
    **scope,
    allowed_function=function,
    ttl=1
)

time.sleep(1.1)

run_test(
    "EXPIRED CAPABILITY",
    short_lived,
    False
)


print("\n" + "=" * 60)
print("ALL 8 CRYPTOGRAPHIC TESTS PASSED")
print("=" * 60)
