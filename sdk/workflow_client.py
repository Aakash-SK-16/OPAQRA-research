
import os

from pathlib import Path

import requests

from cryptography.hazmat.primitives import serialization

from opaqra_core.proof import (
    RequestSigner,
    canonical
)


ROOT = Path(__file__).resolve().parent.parent


class WorkflowClient:

    def __init__(self, ticket):

        self.ticket = ticket

        self.base_url = os.getenv(
            "OPAQRA_WORKFLOW_URL",
            "http://127.0.0.1:8101"
        )

        private_key = (
            serialization.load_pem_private_key(
                (
                    ROOT / ".opaqra_lab/agent_private.pem"
                ).read_bytes(),
                password=None
            )
        )

        self.signer = RequestSigner(private_key)

    def post(self, endpoint, payload):

        body = canonical(payload)

        headers = self.signer.sign(
            "POST",
            endpoint,
            body
        )

        response = requests.post(
            self.base_url + endpoint,
            data=body,
            headers=headers,
            timeout=40
        )

        return response.status_code, response.json()

    def request_reference(self):

        return self.post(
            "/workflow/references",
            {"ticket": self.ticket}
        )

    def execute(self, reference):

        return self.post(
            "/workflow/execute",
            {
                "ticket": self.ticket,
                "reference": reference
            }
        )
