
import json
import time
import uuid

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey
)


def serialize(data):
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")


class CapabilityIssuer:

    def __init__(self):
        self._private_key = Ed25519PrivateKey.generate()

    def public_key(self):
        return self._private_key.public_key()

    def issue(
        self,
        agent_id,
        resource,
        employee_id,
        operation_id,
        allowed_function,
        ttl=120
    ):

        if not 0 < ttl <= 300:
            raise ValueError("Invalid capability lifetime")

        now = time.time()

        payload = {
            "capability_id": str(uuid.uuid4()),
            "agent_id": agent_id,
            "resource": resource,
            "employee_id": employee_id,
            "operation_id": operation_id,
            "allowed_function": allowed_function,
            "issued_at": now,
            "expires_at": now + ttl
        }

        signature = self._private_key.sign(
            serialize(payload)
        )

        return {
            "payload": payload,
            "signature": signature.hex()
        }


class CapabilityVerifier:

    def __init__(self, public_key):
        self.public_key = public_key

    def verify(
        self,
        capability,
        agent_id,
        resource,
        employee_id,
        operation_id,
        function
    ):

        try:

            payload = capability["payload"]

            signature = bytes.fromhex(
                capability["signature"]
            )

            self.public_key.verify(
                signature,
                serialize(payload)
            )

            now = time.time()

            if now < payload["issued_at"]:
                return {
                    "authorized": False,
                    "reason": "Capability not yet valid"
                }

            if now >= payload["expires_at"]:
                return {
                    "authorized": False,
                    "reason": "Capability expired"
                }

            expected = {
                "agent_id": agent_id,
                "resource": resource,
                "employee_id": employee_id,
                "operation_id": operation_id,
                "allowed_function": function
            }

            for field, value in expected.items():

                if payload.get(field) != value:

                    return {
                        "authorized": False,
                        "reason": f"{field} mismatch"
                    }

            return {
                "authorized": True,
                "reason": "Valid signed capability"
            }

        except InvalidSignature:

            return {
                "authorized": False,
                "reason": "Invalid digital signature"
            }

        except (KeyError, TypeError, ValueError, AttributeError):

            return {
                "authorized": False,
                "reason": "Malformed capability"
            }
