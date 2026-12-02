
import json
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from opaqra_core.key import CapabilityIssuer


ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / ".opaqra_lab"

LAB.mkdir(exist_ok=True)
LAB.chmod(0o700)

issuer = CapabilityIssuer()

# Export only the public verification key
public_key = issuer.public_key().public_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PublicFormat.SubjectPublicKeyInfo
)

(LAB / "issuer_public.pem").write_bytes(public_key)

capabilities = []

# Administrator approves three separate operations
for i in range(3):

    capability = issuer.issue(
        agent_id="AGENT001",
        resource="HR_SERVICE",
        employee_id="EMP001",
        operation_id=str(uuid.uuid4()),
        allowed_function="check_bonus_eligibility",
        ttl=300
    )

    capabilities.append(capability)

    print(f"Capability {i + 1}: Issued successfully")

path = LAB / "capabilities.json"

path.write_text(
    json.dumps(capabilities, indent=2)
)

path.chmod(0o600)

print("\nPublic verification key exported.")
print("3 task-specific capabilities generated.")
print("Validity: 300 seconds")
print("Private signing key was not exported.")
