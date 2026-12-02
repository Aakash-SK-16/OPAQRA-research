
import json
import time
import uuid
import hashlib
import os

from pathlib import Path
from cryptography.hazmat.primitives import serialization
from opaqra_core.proof import canonical


ROOT = Path(__file__).resolve().parent.parent

KEYS = ROOT / "deployment/flow-keys"

LAB = ROOT / ".opaqra_lab"

LAB.mkdir(exist_ok=True)


admin = serialization.load_pem_private_key(
    (KEYS / "admin/signing.pem").read_bytes(),
    password=None
)


fingerprint = hashlib.sha256(
    (KEYS / "public/agent_signing.pem").read_bytes()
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


signature = admin.sign(
    canonical(payload)
).hex()


ticket = {
    "payload": payload,
    "signature": signature
}


target = LAB / "staged_workflow_ticket.json"

temporary = LAB / "staged_workflow_ticket.tmp"

fd = os.open(
    str(temporary),
    os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
    0o600
)

with os.fdopen(fd, "w") as file:
    json.dump(ticket, file, indent=2)

os.chmod(temporary, 0o600)

os.replace(temporary, target)


print("=" * 60)
print("OPAQRA STAGED WORKFLOW AUTHORIZED")
print("=" * 60)

print("Protocol:", payload["protocol"])
print("Department:", payload["department"])
print("Principal:", payload["principal"])
print("Operation:", payload["operation"])
print("Bonus policy: 10%")
print("Validity: 300 seconds")
print("Signature encoding: HEX")
print("Agent identity: Bound")
print("Staged authorization ticket created.")
