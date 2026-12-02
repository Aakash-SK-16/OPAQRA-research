
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey
)


ROOT = Path(__file__).resolve().parent
KEYS = ROOT / "flow-keys"

if KEYS.exists():
    raise SystemExit(
        "Resource keys already exist. Refusing to overwrite."
    )

KEYS.mkdir(mode=0o700)

public_dir = KEYS / "public"
public_dir.mkdir(mode=0o755)


def save_private(path, key):

    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()
        )
    )

    path.chmod(0o600)


def save_public(path, key):

    path.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )

    path.chmod(0o644)


print("=" * 55)
print("OPAQRA - DISTRIBUTED RESOURCE IDENTITIES")
print("=" * 55)


for role in ("hr", "payroll", "notification"):

    private_dir = KEYS / role
    private_dir.mkdir(mode=0o700)

    signing_key = Ed25519PrivateKey.generate()
    encryption_key = X25519PrivateKey.generate()

    save_private(
        private_dir / "signing.pem",
        signing_key
    )

    save_private(
        private_dir / "encryption.pem",
        encryption_key
    )

    save_public(
        public_dir / f"{role}_signing.pem",
        signing_key
    )

    save_public(
        public_dir / f"{role}_encryption.pem",
        encryption_key
    )

    print(f"\n[{role.upper()}]")
    print("Ed25519 identity: Created")
    print("X25519 identity: Created")
    print("Private keys: Resource-specific")


admin_dir = KEYS / "admin"
admin_dir.mkdir(mode=0o700)

admin_key = Ed25519PrivateKey.generate()

save_private(
    admin_dir / "signing.pem",
    admin_key
)

save_public(
    public_dir / "admin_signing.pem",
    admin_key
)

print("\n[ADMINISTRATOR]")
print("Workflow authorization key: Created")

print("\nALL RESOURCE IDENTITIES PROVISIONED")
