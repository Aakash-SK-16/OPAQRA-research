
from pathlib import Path

from fastapi import FastAPI, HTTPException, Depends

from opaqra_core.bound import DisclosureGuard

from services.resource_server import (
    ReferenceRequest,
    ExecutionRequest,
    authorize,
    generate_reference,
    execute_operation
)

from services.secure_resource import (
    require_proof,
    secure_health
)


ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / ".opaqra_lab"

guard = DisclosureGuard(
    LAB / "disclosure.db"
)

DISCLOSURE_BUDGET = 3
DISCLOSURE_COST = 1

app = FastAPI(
    title="OPAQRA Bounded Resource Service",
    version="0.3.0"
)


@app.get("/")
def health():

    return {
        **secure_health(),
        "disclosure_control": True
    }


@app.post(
    "/references",
    dependencies=[Depends(require_proof)]
)
def bounded_reference(request: ReferenceRequest):

    return generate_reference(request)


@app.post(
    "/execute",
    dependencies=[Depends(require_proof)]
)
def bounded_execute(request: ExecutionRequest):

    # Verify signed execution authority
    payload = authorize(request)

    # Validate reference and compute internally
    result = execute_operation(request)

    # Use verified identity and record scope
    decision = guard.authorize(
        principal_id=payload["agent_id"],
        resource_id=payload["resource"],
        record_id=payload["employee_id"],
        field="salary",
        budget=DISCLOSURE_BUDGET,
        cost=DISCLOSURE_COST
    )

    if not decision["authorized"]:

        print(
            "[OPAQRA BOUND] "
            "Disclosure budget exhausted"
        )

        raise HTTPException(
            status_code=403,
            detail="Disclosure budget exhausted"
        )

    print(
        "[OPAQRA BOUND] Disclosure approved"
    )

    print(
        "[OPAQRA BOUND] Remaining budget:",
        decision["remaining_budget"]
    )

    return {
        **result,
        "disclosure_control": True
    }
