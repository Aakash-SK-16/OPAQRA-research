import os

from pathlib import Path

import requests

from cryptography.hazmat.primitives import serialization

from sdk.client import OpaqraClient
from opaqra_core.proof import RequestSigner, canonical


ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / ".opaqra_lab"


class SecureOpaqraClient(OpaqraClient):

    def __init__(
        self,
        capability,
        base_url="http://127.0.0.1:8001"
    ):

        super().__init__(
            capability,
            os.getenv("OPAQRA_RESOURCE_URL", base_url)
        )

        private_key = serialization.load_pem_private_key(
            (LAB / "agent_private.pem").read_bytes(),
            password=None
        )

        self.signer = RequestSigner(private_key)

    def _post(self, endpoint, data):

        body = canonical(data)

        headers = self.signer.sign(
            "POST",
            endpoint,
            body
        )

        try:

            response = requests.post(
                self.base_url + endpoint,
                data=body,
                headers=headers,
                timeout=10
            )

            result = response.json()

            if response.status_code != 200:

                return {
                    "error": result.get(
                        "detail",
                        "Request rejected"
                    ),
                    "status_code": response.status_code
                }

            return result

        except requests.RequestException:

            return {
                "error": "Resource service unavailable"
            }

        except ValueError:

            return {
                "error": "Invalid resource response"
            }
