
import time
import hashlib

from pathlib import Path

import requests

from fastapi import (
    FastAPI,
    Request,
    HTTPException,
    Depends
)

from cryptography.exceptions import InvalidSignature

import api as legacy

from opaqra_core.handoff import canonical
from opaqra_core.proof import ResourceRequestVerifier
from opaqra_core.stage_bound import BoundedStageRegistry, BudgetExceeded

from worker import (
    identify_eligible_employees,
    calculate_bonus,
    prepare_notification
)


ROLE = legacy.ROLE
RESOURCE = ROLE.upper() + "_SERVICE"

STATE = Path("/state")

registry = BoundedStageRegistry(
    STATE / "stages.db",
    RESOURCE
)

agent_key_bytes = (
    Path("/keys/public/agent_signing.pem")
    .read_bytes()
)

agent_fingerprint = hashlib.sha256(
    agent_key_bytes
).hexdigest()

verifier = ResourceRequestVerifier(
    legacy.public_key("agent_signing.pem"),
    STATE / "stage_nonces.db",
    RESOURCE
)

app = FastAPI(
    title=f"OPAQRA Stage API - {RESOURCE}"
)


def authorize(ticket):

    try:

        payload = ticket["payload"]

        legacy.admin_public.verify(
            bytes.fromhex(ticket["signature"]),
            canonical(payload)
        )

        expected = {
            "protocol": "OPAQRA-STAGED-V1",
            "principal": "AGENT001",
            "department": "Engineering",
            "operation": "prepare_bonus_notifications",
            "bonus_percent": 10,
            "agent_key_fingerprint":
                agent_fingerprint
        }

        for key, value in expected.items():

            if payload.get(key) != value:
                raise ValueError("Policy mismatch")

        if not (
            payload["issued_at"]
            <= time.time()
            < payload["expires_at"]
        ):
            raise ValueError("Ticket expired")

        return payload

    except (
        InvalidSignature,
        ValueError,
        TypeError,
        KeyError
    ):

        raise HTTPException(
            status_code=403,
            detail="Invalid staged authorization"
        )


def digest_ticket(ticket):

    return hashlib.sha256(
        canonical(ticket)
    ).hexdigest()


async def require_proof(request: Request):

    valid, reason = verifier.verify(
        request.method,
        request.url.path,
        await request.body(),
        request.headers
    )

    if not valid:

        raise HTTPException(
            status_code=401,
            detail=reason
        )


def issue(ticket, payload, protected_data):

    try:

        reference = registry.issue(
            payload["workflow_id"],
            digest_ticket(ticket),
            payload["principal"],
            protected_data,
            payload["expires_at"]
        )

    except ValueError as error:

        raise HTTPException(
            status_code=409,
            detail=str(error)
        )

    return {
        "reference": reference,
        "stage": ROLE.upper(),
        "resource": RESOURCE
    }


def handoff(recipient, port, ticket,
            workflow_id, action, protected_data):

    envelope = legacy.seal(
        recipient,
        workflow_id,
        action,
        protected_data
    )

    response = requests.post(
        f"http://{recipient}:{port}/internal/inbox",
        json={
            "ticket": ticket,
            "envelope": envelope
        },
        timeout=15
    )

    response.raise_for_status()

    result = response.json()

    if (
        result.get("stage") != recipient.upper()
        or result.get("resource")
            != recipient.upper() + "_SERVICE"
        or not isinstance(result.get("reference"), str)
    ):
        raise ValueError("Invalid downstream response")

    return {
        "reference": result["reference"],
        "stage": result["stage"],
        "resource": result["resource"]
    }


@app.get("/")
def health():

    return {
        "resource": RESOURCE,
        "status": "online",
        "mode": "resource-owned staged execution"
    }


if ROLE == "hr":

    @app.post(
        "/stage/hr/start",
        dependencies=[Depends(require_proof)]
    )
    def start(body: dict):

        ticket = body.get("ticket", {})
        payload = authorize(ticket)

        return issue(ticket, payload, {})


else:

    @app.post("/internal/inbox")
    def inbox(body: dict):

        ticket = body.get("ticket", {})
        payload = authorize(ticket)

        if ROLE == "payroll":

            sender = "hr"
            action = "calculate_bonus"

        else:

            sender = "payroll"
            action = "prepare_notifications"

        protected_data = legacy.receive(
            body.get("envelope", {}),
            sender,
            payload["workflow_id"],
            action
        )

        return issue(
            ticket,
            payload,
            protected_data
        )


@app.post(
    f"/stage/{ROLE}/execute",
    dependencies=[Depends(require_proof)]
)
def execute(body: dict):

    ticket = body.get("ticket", {})
    payload = authorize(ticket)

    reference = body.get("reference")

    if not isinstance(reference, str):

        raise HTTPException(
            status_code=400,
            detail="Invalid reference format"
        )

    workflow_id = payload["workflow_id"]

    try:

        protected_data = registry.consume(
            reference,
            workflow_id,
            digest_ticket(ticket),
            payload["principal"]
        )

    except BudgetExceeded:

        raise HTTPException(
            status_code=429,
            detail="Resource operation budget exhausted"
        )

    except ValueError as error:

        raise HTTPException(
            status_code=403,
            detail=str(error)
        )

    try:

        if ROLE == "hr":

            employees = identify_eligible_employees()

            result = handoff(
                "payroll",
                8112,
                ticket,
                workflow_id,
                "calculate_bonus",
                {"employees": employees}
            )

            registry.complete(workflow_id)

        elif ROLE == "payroll":

            bonuses = [
                {
                    "employee_id": employee_id,
                    "bonus_paise":
                        calculate_bonus(employee_id)
                }

                for employee_id
                in protected_data["employees"]
            ]

            result = handoff(
                "notification",
                8113,
                ticket,
                workflow_id,
                "prepare_notifications",
                {"bonuses": bonuses}
            )

            registry.complete(workflow_id)

        else:

            notifications = []

            for item in protected_data["bonuses"]:

                notification = prepare_notification(
                    item["employee_id"],
                    item["bonus_paise"]
                )

                notifications.append({
                    "employee_id": item["employee_id"],
                    **notification
                })

            registry.complete(
                workflow_id,
                notifications
            )

            result = {
                "stage": "COMPLETED",
                "status": "completed",
                "notifications": "prepared"
            }

        print(
            f"[{RESOURCE}] Stage completed",
            flush=True
        )

        return {
            **result,
            "reference_status": "consumed"
        }

    except Exception:

        registry.fail(workflow_id)

        raise HTTPException(
            status_code=502,
            detail=(
                "Stage completion unconfirmed. "
                "Inspect resource state before retrying."
            )
        )



from opaqra_core.trace_middleware import install_trace

install_trace(
    app,
    RESOURCE,
    STATE / "security_trace.db"
)


from opaqra_core.completion_receipt import install_completion_receipt
install_completion_receipt(app, RESOURCE, STATE, require_proof, authorize)
