
import sys
import json

from pathlib import Path

from sdk.secure_client import SecureOpaqraClient


LAB = Path("/app/.opaqra_lab")

capabilities = json.loads(
    (LAB / "capabilities.json").read_text()
)

start = int(sys.argv[1])
end = int(sys.argv[2])

references = set()

accepted = 0
rejected = 0


print("=" * 60)
print("OPAQRA BOUND - INTEGRATED RESOURCE LAB")
print("=" * 60)


for index in range(start, end):

    capability = capabilities[index]

    client = SecureOpaqraClient(capability)

    print(f"\n[OPERATION {index + 1}]")

    print(
        "Operation ID:",
        client.operation_id
    )

    reference_result = client.generate_reference(
        "EMP001"
    )

    assert "reference" in reference_result, (
        reference_result
    )

    reference = reference_result["reference"]

    assert reference not in references

    references.add(reference)

    print(
        "Reference:",
        reference[:16] + "..."
    )

    result = client.execute(reference)

    print("Response:", result)

    if index < 3:

        assert result.get("eligible") is True
        assert result.get("disclosure_control") is True
        assert "salary" not in result

        accepted += 1

        print("Disclosure: APPROVED")

    else:

        assert result.get("status_code") == 403

        assert result.get("error") == (
            "Disclosure budget exhausted"
        )

        assert "eligible" not in result

        rejected += 1

        print("Disclosure: BLOCKED")

    # Every reference must remain single-use
    replay = client.execute(reference)

    assert replay.get("status_code") == 403

    print("Reference replay: REJECTED")


print("\n" + "=" * 60)
print("INTEGRATED DISCLOSURE TEST RESULTS")
print("=" * 60)

print("Operations tested:", end - start)
print("Approved disclosures:", accepted)
print("Blocked disclosures:", rejected)

print("\nALL SELECTED BOUND API CHECKS PASSED")
