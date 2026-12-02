
from pathlib import Path

import requests

from cryptography.hazmat.primitives import serialization

from opaqra_core.proof import StagedRequestSigner, canonical


ROOT = Path(__file__).resolve().parent.parent


class StagedWorkflowClient:

    ROUTES = {
        "start": (8111, "/stage/hr/start"),
        "hr": (8111, "/stage/hr/execute"),
        "payroll": (8112, "/stage/payroll/execute"),
        "notification": (
            8113,
            "/stage/notification/execute"
        )
    }

    def __init__(self, ticket):

        self.ticket = ticket

        private_key = serialization.load_pem_private_key(
            (
                ROOT / ".opaqra_lab/agent_private.pem"
            ).read_bytes(),
            password=None
        )

        self.signer = StagedRequestSigner(private_key)

    def request(self, stage, reference=None):

        port, endpoint = self.ROUTES[stage]

        payload = {
            "ticket": self.ticket
        }

        if reference is not None:
            payload["reference"] = reference

        body = canonical(payload)

        headers = self.signer.sign(
            "POST",
            endpoint,
            body
        )

        response = requests.post(
            f"http://127.0.0.1:{port}{endpoint}",
            data=body,
            headers=headers,
            timeout=40,
            allow_redirects=False
        )

        return response.status_code, response.json()

    def start(self):
        return self.request("start")

    def execute_hr(self, reference):
        return self.request("hr", reference)

    def execute_payroll(self, reference):
        return self.request("payroll", reference)

    def execute_notification(self, reference):
        return self.request("notification", reference)
