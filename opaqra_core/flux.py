
import secrets
import time
import threading


class OpaqraFlux:

    def __init__(self):
        self.references = {}
        self.lock = threading.Lock()

    def generate(
        self,
        record_id,
        field,
        operation_id,
        allowed_function,
        ttl=60
    ):

        with self.lock:

            reference = "opq_" + secrets.token_urlsafe(32)

            self.references[reference] = {
                "record_id": record_id,
                "field": field,
                "operation_id": operation_id,
                "allowed_function": allowed_function,
                "created_at": time.time(),
                "expires_at": time.monotonic() + ttl
            }

        return reference

    def consume(
        self,
        reference,
        operation_id,
        function
    ):

        with self.lock:

            entry = self.references.get(reference)

            if entry is None:
                raise ValueError(
                    "Invalid or consumed reference"
                )

            if time.monotonic() >= entry["expires_at"]:

                del self.references[reference]

                raise ValueError("Reference expired")

            if entry["operation_id"] != operation_id:
                raise ValueError("Operation mismatch")

            if entry["allowed_function"] != function:
                raise ValueError("Function not authorized")

            # Invalidate the reference atomically
            del self.references[reference]

            return entry

    def cleanup(self):

        with self.lock:

            now = time.monotonic()

            expired = [
                ref for ref, entry in self.references.items()
                if entry["expires_at"] <= now
            ]

            for ref in expired:
                del self.references[ref]

            return len(expired)

    def active_count(self):

        self.cleanup()

        with self.lock:
            return len(self.references)
