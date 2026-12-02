
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from cryptography.hazmat.primitives import serialization

from opaqra_core.key import CapabilityVerifier

from services.protected_hr import (
    create_salary_reference,
    check_bonus_eligibility,
    flux
)


ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / ".opaqra_lab"

public_key = serialization.load_pem_public_key(
    (LAB / "issuer_public.pem").read_bytes()
)

verifier = CapabilityVerifier(public_key)

app = FastAPI(
    title="OPAQRA Resource Service",
    version="0.1.0"
)

# Single-process capability replay registry
issued_capabilities = set()
registry_lock = threading.Lock()


class ReferenceRequest(BaseModel):

    employee_id: str
    operation_id: str
    capability: dict


class ExecutionRequest(BaseModel):

    employee_id: str
    operation_id: str
    reference: str
    capability: dict


def authorize(request):

    # Independent resource-local policy
    if request.employee_id != "EMP001":

        raise HTTPException(
            status_code=403,
            detail="Employee outside approved lab scope"
        )

    result = verifier.verify(
        capability=request.capability,
        agent_id="AGENT001",
        resource="HR_SERVICE",
        employee_id=request.employee_id,
        operation_id=request.operation_id,
        function="check_bonus_eligibility"
    )

    if not result["authorized"]:

        raise HTTPException(
            status_code=403,
            detail=result["reason"]
        )

    return request.capability["payload"]


@app.get("/")
def health():

    return {
        "service": "OPAQRA HR Resource",
        "status": "online",
        "active_references": flux.active_count()
    }


@app.post("/references")
def generate_reference(request: ReferenceRequest):

    payload = authorize(request)

    capability_id = payload["capability_id"]

    with registry_lock:

        if capability_id in issued_capabilities:

            raise HTTPException(
                status_code=409,
                detail="Capability already used for reference issuance"
            )

        # Bind reference to the verified capability ID
        result = create_salary_reference(
            request.employee_id,
            capability_id
        )

        if "error" in result:

            raise HTTPException(
                status_code=400,
                detail=result["error"]
            )

        issued_capabilities.add(capability_id)

    print("[OPAQRA FLUX] Ephemeral reference generated")

    return result


@app.post("/execute")
def execute_operation(request: ExecutionRequest):

    payload = authorize(request)

    result = check_bonus_eligibility(
        request.reference,
        payload["capability_id"]
    )

    if "error" in result:

        raise HTTPException(
            status_code=403,
            detail=result["error"]
        )

    print("[OPAQRA CORE] Protected computation completed")

    return result
