from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / ".opaqra_lab"

LAB.mkdir(exist_ok=True)
LAB.chmod(0o700)

private_path = LAB / "agent_private.pem"
public_path = LAB / "agent_public.pem"

if private_path.exists():
    raise SystemExit(
        "Agent identity already exists."
    )

private_key = Ed25519PrivateKey.generate()
public_key = private_key.public_key()

private_path.write_bytes(
    private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()
    )
)

private_path.chmod(0o600)

public_path.write_bytes(
    public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
)

print("OPAQRA AGENT IDENTITY CREATED")
print("Agent ID: AGENT001")
print("Private signing key generated.")
print("Public verification key generated.")
