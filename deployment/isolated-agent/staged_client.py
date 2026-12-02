"""Container-only SDK. The original host SDK is not modified."""
from pathlib import Path
import requests
from cryptography.hazmat.primitives import serialization
from opaqra_core.proof import StagedRequestSigner, canonical

ROOT = Path(__file__).resolve().parent.parent

class StagedWorkflowClient:
    ROUTES = {
        'start': ('hr', 8111, '/stage/hr/start'),
        'hr': ('hr', 8111, '/stage/hr/execute'),
        'payroll': ('payroll', 8112, '/stage/payroll/execute'),
        'notification': ('notification', 8113, '/stage/notification/execute'),
    }

    def __init__(self, ticket):
        self.ticket = ticket
        key = serialization.load_pem_private_key(
            (ROOT / '.opaqra_lab/agent_private.pem').read_bytes(), password=None)
        self.signer = StagedRequestSigner(key)
        self.session = requests.Session()
        self.session.trust_env = False

    def request(self, stage, reference=None):
        host, port, endpoint = self.ROUTES[stage]
        payload = {'ticket': self.ticket}
        if reference is not None:
            payload['reference'] = reference
        body = canonical(payload)
        response = self.session.post(
            f'http://{host}:{port}{endpoint}', data=body,
            headers=self.signer.sign('POST', endpoint, body),
            timeout=40, allow_redirects=False)
        return response.status_code, response.json()

    def start(self):
        return self.request('start')

    def execute_hr(self, reference):
        return self.request('hr', reference)

    def execute_payroll(self, reference):
        return self.request('payroll', reference)

    def execute_notification(self, reference):
        return self.request('notification', reference)
