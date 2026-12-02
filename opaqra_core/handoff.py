
import os
import json
import time
import uuid
import sqlite3

from contextlib import closing

from cryptography.exceptions import (
    InvalidSignature,
    InvalidTag
)

from cryptography.hazmat.primitives import (
    hashes,
    serialization
)

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)

from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey
)

from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def canonical(data):

    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")


def derive_key(shared_secret, header):

    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=b"OPAQRA-HANDOFF-V1:" + canonical(header)
    ).derive(shared_secret)


class ResourceIdentity:

    def __init__(self, resource_id):

        self.resource_id = resource_id

        self.signing_key = (
            Ed25519PrivateKey.generate()
        )

        self.encryption_key = (
            X25519PrivateKey.generate()
        )

    def signing_public_key(self):

        return self.signing_key.public_key()

    def encryption_public_key(self):

        return self.encryption_key.public_key()


class HandoffEngine:

    def __init__(self, identity, replay_db):

        self.identity = identity
        self.replay_db = str(replay_db)

        with closing(sqlite3.connect(
            self.replay_db
        )) as conn:

            with conn:

                conn.execute("""
                    CREATE TABLE IF NOT EXISTS
                    consumed_handoffs (
                        sender TEXT NOT NULL,
                        handoff_id TEXT NOT NULL,
                        consumed_at REAL NOT NULL,

                        PRIMARY KEY (
                            sender,
                            handoff_id
                        )
                    )
                """)

    def seal(
        self,
        recipient_id,
        recipient_public_key,
        workflow_id,
        action,
        payload,
        ttl=120
    ):

        if not 0 < ttl <= 300:
            raise ValueError("Invalid handoff lifetime")

        now = time.time()

        header = {
            "protocol": "OPAQRA-HANDOFF-V1",
            "handoff_id": str(uuid.uuid4()),
            "sender": self.identity.resource_id,
            "recipient": recipient_id,
            "workflow_id": workflow_id,
            "action": action,
            "issued_at": now,
            "expires_at": now + ttl
        }

        ephemeral_key = (
            X25519PrivateKey.generate()
        )

        ephemeral_public = (
            ephemeral_key.public_key().public_bytes(
                encoding=serialization.Encoding.Raw,
                format=serialization.PublicFormat.Raw
            )
        )

        shared_secret = ephemeral_key.exchange(
            recipient_public_key
        )

        encryption_key = derive_key(
            shared_secret,
            header
        )

        nonce = os.urandom(12)

        ciphertext = AESGCM(
            encryption_key
        ).encrypt(
            nonce,
            canonical(payload),
            canonical(header)
        )

        envelope = {
            "header": header,
            "ephemeral_public_key":
                ephemeral_public.hex(),
            "nonce": nonce.hex(),
            "ciphertext": ciphertext.hex()
        }

        signature = (
            self.identity.signing_key.sign(
                canonical(envelope)
            )
        )

        return {
            **envelope,
            "signature": signature.hex()
        }

    def _authenticate(
        self,
        envelope,
        sender_public_key,
        expected_sender,
        expected_workflow,
        expected_action
    ):

        try:

            unsigned = {
                key: value
                for key, value in envelope.items()
                if key != "signature"
            }

            sender_public_key.verify(
                bytes.fromhex(envelope["signature"]),
                canonical(unsigned)
            )

            header = envelope["header"]

            if header["protocol"] != "OPAQRA-HANDOFF-V1":
                raise ValueError("Invalid protocol")

            if header["recipient"] != self.identity.resource_id:
                raise ValueError("Recipient mismatch")

            if header["sender"] != expected_sender:
                raise ValueError("Sender mismatch")

            if header["workflow_id"] != expected_workflow:
                raise ValueError("Workflow mismatch")

            if header["action"] != expected_action:
                raise ValueError("Action mismatch")

            now = time.time()

            if now < header["issued_at"]:
                raise ValueError("Handoff not yet valid")

            if now >= header["expires_at"]:
                raise ValueError("Handoff expired")

            ephemeral_public = (
                X25519PublicKey.from_public_bytes(
                    bytes.fromhex(
                        envelope["ephemeral_public_key"]
                    )
                )
            )

            shared_secret = (
                self.identity.encryption_key.exchange(
                    ephemeral_public
                )
            )

            encryption_key = derive_key(
                shared_secret,
                header
            )

            plaintext = AESGCM(
                encryption_key
            ).decrypt(
                bytes.fromhex(envelope["nonce"]),
                bytes.fromhex(envelope["ciphertext"]),
                canonical(header)
            )

            payload = json.loads(plaintext)

        except InvalidSignature:

            raise ValueError(
                "Invalid sender signature"
            ) from None

        except InvalidTag:

            raise ValueError(
                "Encrypted payload authentication failed"
            ) from None

        except (KeyError, TypeError, AttributeError):

            raise ValueError(
                "Malformed handoff"
            ) from None

        return header, payload

    def open(
        self,
        envelope,
        sender_public_key,
        expected_sender,
        expected_workflow,
        expected_action
    ):

        header, payload = self._authenticate(
            envelope, sender_public_key, expected_sender,
            expected_workflow, expected_action
        )
        now = time.time()

        # Consume the authenticated handoff atomically.

        try:

            with closing(sqlite3.connect(
                self.replay_db,
                timeout=10
            )) as conn:

                with conn:

                    conn.execute(
                        """
                        INSERT INTO consumed_handoffs
                        VALUES (?, ?, ?)
                        """,
                        (
                            header["sender"],
                            header["handoff_id"],
                            now
                        )
                    )

        except sqlite3.IntegrityError:

            raise ValueError(
                "Handoff replay detected"
            ) from None

        return payload
