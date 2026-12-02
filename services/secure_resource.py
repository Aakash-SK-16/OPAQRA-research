
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException, Depends
from cryptography.hazmat.primitives import serialization

from opaqra_core.proof import RequestVerifier

from services.resource_server import (
    ReferenceRequest,
    ExecutionRequest,
    generate_reference,
    execute_operation,
    health
)


ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / ".opaqra_lab"

agent_public_key = serialization.load_pem_public_key(
    (LAB / "agent_public.pem").read_bytes()
)

proof_verifier = RequestVerifier(
    agent_public_key,
    LAB / "nonces.db"
)

app = FastAPI(
    title="OPAQRA Secure Resource Service",
    version="0.2.0"
)


async def require_proof(request: Request):

    body = await request.body()

    valid, reason = proof_verifier.verify(
        method=request.method,
        path=request.url.path,
        body=body,
        headers=request.headers
    )

    if not valid:

        print("[OPAQRA KEY] Rejected:", reason)

        raise HTTPException(
            status_code=401,
            detail=reason
        )

    print("[OPAQRA KEY] Agent identity verified")


@app.get("/")
def secure_health():

    return {
        **health(),
        "proof_of_possession": True,
        "request_replay_protection": True
    }


@app.post(
    "/references",
    dependencies=[Depends(require_proof)]
)
def secure_reference(request: ReferenceRequest):

    return generate_reference(request)


@app.post(
    "/execute",
    dependencies=[Depends(require_proof)]
)
def secure_execute(request: ExecutionRequest):

    return execute_operation(request)
