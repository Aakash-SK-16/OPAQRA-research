
import hashlib

from pathlib import Path
from contextlib import closing

import sqlite3

from fastapi import (
    FastAPI,
    Request,
    HTTPException,
    Depends
)

from cryptography.hazmat.primitives import serialization

import api as legacy

from opaqra_core.proof import RequestVerifier
from opaqra_core.handoff import canonical

from opaqra_core.workflow_reference import (
    WorkflowReferenceRegistry
)


if legacy.ROLE != "hr":

    # Preserve existing encrypted handoff endpoints.
    app = legacy.app

else:

    STATE = Path("/state")

    key_bytes = Path(
        "/keys/public/agent_signing.pem"
    ).read_bytes()

    agent_public = (
        serialization.load_pem_public_key(
            key_bytes
        )
    )

    agent_fingerprint = hashlib.sha256(
        key_bytes
    ).hexdigest()

    verifier = RequestVerifier(
        agent_public,
        STATE / "agent_nonces.db"
    )

    registry = WorkflowReferenceRegistry(
        STATE / "workflow_references.db"
    )

    app = FastAPI(
        title="OPAQRA Secure Distributed HR",
        version="0.5.0"
    )


    async def require_proof(request: Request):

        body = await request.body()

        valid, reason = verifier.verify(
            request.method,
            request.url.path,
            body,
            request.headers
        )

        if not valid:

            raise HTTPException(
                status_code=401,
                detail=reason
            )


    def authorize_bound(ticket):

        workflow_id = legacy.authorize(ticket)

        fingerprint = ticket["payload"].get(
            "agent_key_fingerprint"
        )

        if fingerprint != agent_fingerprint:

            raise HTTPException(
                status_code=403,
                detail="Agent key binding mismatch"
            )

        return workflow_id


    def ticket_digest(ticket):

        return hashlib.sha256(
            canonical(ticket)
        ).hexdigest()


    @app.get("/")
    def health():

        return {
            "resource": "HR_SERVICE",
            "status": "online",
            "proof_of_possession": True,
            "workflow_reference_control": True
        }


    @app.post(
        "/workflow/references",
        dependencies=[Depends(require_proof)]
    )
    def issue_reference(body: dict):

        ticket = body.get("ticket", {})

        workflow_id = authorize_bound(ticket)

        payload = ticket["payload"]

        with closing(sqlite3.connect(
            legacy.DB
        )) as conn:

            existing = conn.execute(
                """
                SELECT status FROM operations
                WHERE workflow_id = ?
                """,
                (workflow_id,)
            ).fetchone()

        if existing:

            raise HTTPException(
                status_code=409,
                detail="Workflow already processed"
            )

        try:

            return registry.issue(
                workflow_id=workflow_id,
                ticket_hash=ticket_digest(ticket),
                principal=payload["principal"],
                authorization_expiry=payload["expires_at"]
            )

        except ValueError as error:

            raise HTTPException(
                status_code=409,
                detail=str(error)
            )


    @app.post(
        "/workflow/execute",
        dependencies=[Depends(require_proof)]
    )
    def execute_workflow(body: dict):

        ticket = body.get("ticket", {})

        workflow_id = authorize_bound(ticket)

        reference = body.get("reference")

        if not isinstance(reference, str):

            raise HTTPException(
                status_code=400,
                detail="Invalid reference format"
            )

        try:

            registry.consume(
                reference=reference,
                workflow_id=workflow_id,
                ticket_hash=ticket_digest(ticket),
                principal=ticket["payload"]["principal"]
            )

        except ValueError as error:

            raise HTTPException(
                status_code=403,
                detail=str(error)
            )

        # Execute the existing encrypted resource chain.

        result = legacy.start({
            "ticket": ticket
        })

        return {
            **result,
            "reference_status": "consumed"
        }
