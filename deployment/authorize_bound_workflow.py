import hashlib

import json
import time
import uuid

from pathlib import Path
from cryptography.hazmat.primitives import serialization

from opaqra_core.handoff import canonical


ROOT = Path(__file__).resolve().parent.parent

private_key = serialization.load_pem_private_key(
    (
        ROOT / "deployment/flow-keys/admin/signing.pem"
    ).read_bytes(),
    password=None
)

now = time.time()

payload = {
    "protocol": "OPAQRA-WORKFLOW-V1",
    "workflow_id": str(uuid.uuid4()),
    "principal": "AGENT001",
    "department": "Engineering",
    "operation": "prepare_bonus_notifications",
    "bonus_percent": 10,
    "issued_at": now,
    "expires_at": now + 300
}


agent_public = (
    ROOT / "deployment/flow-keys/public/agent_signing.pem"
).read_bytes()

payload["agent_key_fingerprint"] = (
    hashlib.sha256(agent_public).hexdigest()
)

ticket = {
    "payload": payload,
    "signature": private_key.sign(
        canonical(payload)
    ).hex()
}

lab = ROOT / ".opaqra_lab"
lab.mkdir(exist_ok=True, mode=0o700)

path = lab / "workflow_ticket.json"

path.write_text(
    json.dumps(ticket, indent=2)
)

path.chmod(0o600)

print("WORKFLOW AUTHORIZED")
print("Department: Engineering")
print("Bonus policy: 10%")
print("Validity: 300 seconds")
print("Workflow ticket created.")
