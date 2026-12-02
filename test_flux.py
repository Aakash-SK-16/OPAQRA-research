
import json

from services.protected_hr import (
    create_salary_reference,
    check_bonus_eligibility,
    flux
)


print("=" * 55)
print("OPAQRA FLUX - EXECUTION LAB")
print("=" * 55)


print("\n[OPERATION 1]")

result1 = create_salary_reference(
    "EMP001",
    "OP001"
)

ref1 = result1["reference"]

print(json.dumps(result1, indent=2))

print("\n[PROTECTED COMPUTATION]")

print(check_bonus_eligibility(ref1, "OP001"))


print("\n[OPERATION 2 - SAME EMPLOYEE]")

result2 = create_salary_reference(
    "EMP001",
    "OP002"
)

ref2 = result2["reference"]

print(json.dumps(result2, indent=2))


print("\n[REFERENCE ROTATION TEST]")

print("Same employee:", True)
print("Same field:", True)
print("Different references:", ref1 != ref2)


print("\n[OPERATION MISMATCH TEST]")

print(check_bonus_eligibility(ref2, "OP999"))


print("\n[VALID EXECUTION]")

print(check_bonus_eligibility(ref2, "OP002"))


print("\n[REPLAY TEST]")

print(check_bonus_eligibility(ref1, "OP001"))


print("\n[ACTIVE REFERENCES]")

print(flux.active_count())


print("\nOPAQRA Flux test completed.")
