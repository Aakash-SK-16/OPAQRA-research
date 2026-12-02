
import json
import time
import secrets
import hashlib
import sqlite3
from contextlib import closing

from cryptography.exceptions import InvalidSignature


def canonical(data):
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")


def signing_message(method, path, body, timestamp, nonce):

    return canonical({
        "protocol": "OPAQRA-POP-V1",
        "resource": "HR_SERVICE",
        "method": method,
        "path": path,
        "timestamp": timestamp,
        "nonce": nonce,
        "body_hash": hashlib.sha256(body).hexdigest()
    })


class RequestSigner:

    def __init__(self, private_key):
        self.private_key = private_key

    def sign(self, method, path, body):

        timestamp = str(int(time.time()))
        nonce = secrets.token_hex(32)

        message = signing_message(
            method,
            path,
            body,
            timestamp,
            nonce
        )

        signature = self.private_key.sign(message)

        return {
            "Content-Type": "application/json",
            "X-Opaqra-Agent": "AGENT001",
            "X-Opaqra-Timestamp": timestamp,
            "X-Opaqra-Nonce": nonce,
            "X-Opaqra-Signature": signature.hex()
        }


class RequestVerifier:

    def __init__(self, public_key, db_path):

        self.public_key = public_key
        self.db_path = db_path

        with closing(sqlite3.connect(self.db_path)) as conn, conn:

            conn.execute("""
                CREATE TABLE IF NOT EXISTS used_nonces (
                    nonce TEXT PRIMARY KEY,
                    used_at INTEGER NOT NULL
                )
            """)

    def verify(self, method, path, body, headers):

        try:

            agent = headers["X-Opaqra-Agent"]
            timestamp = headers["X-Opaqra-Timestamp"]
            nonce = headers["X-Opaqra-Nonce"]

            signature = bytes.fromhex(
                headers["X-Opaqra-Signature"]
            )

            if agent != "AGENT001":
                return False, "Unknown agent"

            now = int(time.time())

            if abs(now - int(timestamp)) > 30:
                return False, "Request timestamp expired"

            if len(nonce) != 64:
                return False, "Invalid nonce"

            bytes.fromhex(nonce)

            message = signing_message(
                method,
                path,
                body,
                timestamp,
                nonce
            )

            self.public_key.verify(
                signature,
                message
            )

            # Persistent, atomic replay protection
            with closing(sqlite3.connect(self.db_path)) as conn, conn:

                conn.execute(
                    """
                    DELETE FROM used_nonces
                    WHERE used_at < ?
                    """,
                    (now - 120,)
                )

                conn.execute(
                    """
                    INSERT INTO used_nonces
                    VALUES (?, ?)
                    """,
                    (nonce, now)
                )

            return True, "Valid proof of possession"

        except InvalidSignature:
            return False, "Invalid agent signature"

        except sqlite3.IntegrityError:
            return False, "Request replay detected"

        except (KeyError, ValueError, TypeError):
            return False, "Missing or malformed proof"


# V2 is opt-in. The existing V1 API remains unchanged for legacy callers.
PROOF_V2 = "OPAQRA-POP-V2"
PROOF_RESOURCES = frozenset({"HR_SERVICE", "PAYROLL_SERVICE", "NOTIFICATION_SERVICE"})


def resource_signing_message(resource, agent, method, path, body, timestamp, nonce):
    return canonical({
        "protocol": PROOF_V2,
        "resource": resource,
        "agent": agent,
        "method": method,
        "path": path,
        "timestamp": timestamp,
        "nonce": nonce,
        "body_hash": hashlib.sha256(body).hexdigest(),
    })


def _validate_resource(resource):
    if not isinstance(resource, str) or resource not in PROOF_RESOURCES:
        raise ValueError("Unknown proof resource")
    return resource


class ResourceRequestSigner:
    """Sign for one explicitly configured recipient; no V1 fallback."""

    def __init__(self, private_key, resource):
        self.private_key = private_key
        self.resource = _validate_resource(resource)

    def sign(self, method, path, body):
        agent = "AGENT001"
        timestamp = str(int(time.time()))
        nonce = secrets.token_hex(32)
        signature = self.private_key.sign(resource_signing_message(
            self.resource, agent, method, path, body, timestamp, nonce))
        return {
            "Content-Type": "application/json",
            "X-Opaqra-Protocol": PROOF_V2,
            "X-Opaqra-Resource": self.resource,
            "X-Opaqra-Agent": agent,
            "X-Opaqra-Timestamp": timestamp,
            "X-Opaqra-Nonce": nonce,
            "X-Opaqra-Signature": signature.hex(),
        }


class ResourceRequestVerifier(RequestVerifier):
    """V2-only verifier with a trusted local recipient configuration.

    Reuse the existing nonce table in the resource's own database so that
    upgrading does not erase its replay history. V1 and V2 must not be
    offered as fallback alternatives on a migrated endpoint.
    """

    def __init__(self, public_key, db_path, resource):
        self.resource = _validate_resource(resource)
        super().__init__(public_key, db_path)

    def verify(self, method, path, body, headers):
        import re

        try:
            # HTTP names are case-insensitive; duplicate proof headers fail closed.
            values = {}
            for key, value in headers.items():
                name = key.lower()
                if name.startswith("x-opaqra-"):
                    if name in values:
                        return False, "Duplicate proof header"
                    values[name] = value
            if values["x-opaqra-protocol"] != PROOF_V2:
                return False, "Unsupported proof protocol"
            if values["x-opaqra-resource"] != self.resource:
                return False, "Wrong proof resource"
            agent = values["x-opaqra-agent"]
            timestamp = values["x-opaqra-timestamp"]
            nonce = values["x-opaqra-nonce"]
            signature_hex = values["x-opaqra-signature"]
            if agent != "AGENT001":
                return False, "Unknown agent"
            if not re.fullmatch(r"[0-9]{1,12}", timestamp) or str(int(timestamp)) != timestamp:
                return False, "Invalid timestamp"
            if not re.fullmatch(r"[0-9a-f]{64}", nonce):
                return False, "Invalid nonce"
            if not re.fullmatch(r"[0-9a-f]{128}", signature_hex):
                return False, "Invalid signature format"
            now = int(time.time())
            if abs(now - int(timestamp)) > 30:
                return False, "Request timestamp expired"
            self.public_key.verify(bytes.fromhex(signature_hex), resource_signing_message(
                self.resource, agent, method, path, body, timestamp, nonce))
            with closing(sqlite3.connect(self.db_path)) as conn, conn:
                conn.execute("DELETE FROM used_nonces WHERE used_at < ?", (now - 120,))
                conn.execute("INSERT INTO used_nonces VALUES (?, ?)", (nonce, now))
            return True, "Valid resource-bound proof"
        except InvalidSignature:
            return False, "Invalid agent signature"
        except sqlite3.IntegrityError:
            return False, "Request replay detected"
        except sqlite3.Error:
            return False, "Proof storage unavailable"
        except (KeyError, ValueError, TypeError, AttributeError):
            return False, "Missing or malformed proof"


class StagedRequestSigner:
    """V2 only; fixed, trusted local staged POST routes, no fallback."""

    ROUTES = {
        "/stage/hr/start": "HR_SERVICE",
        "/stage/hr/execute": "HR_SERVICE",
        "/stage/payroll/execute": "PAYROLL_SERVICE",
        "/stage/notification/execute": "NOTIFICATION_SERVICE",
        "/stage/notification/receipt": "NOTIFICATION_SERVICE",
    }

    def __init__(self, private_key):
        self.signers = {
            resource: ResourceRequestSigner(private_key, resource)
            for resource in PROOF_RESOURCES
        }

    def sign(self, method, path, body):
        if method != "POST" or path not in self.ROUTES:
            raise ValueError("Unrecognized staged proof route")
        return self.signers[self.ROUTES[path]].sign(method, path, body)
