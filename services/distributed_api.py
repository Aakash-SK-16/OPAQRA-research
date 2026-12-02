
import os
import time
import sqlite3

from pathlib import Path
from contextlib import closing

import requests

from fastapi import FastAPI, HTTPException
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization

from opaqra_core.handoff import (
    ResourceIdentity,
    HandoffEngine,
    canonical
)

from worker import (
    identify_eligible_employees,
    calculate_bonus,
    prepare_notification
)


ROLE = os.environ["OPAQRA_ROLE"]
RESOURCE_ID = ROLE.upper() + "_SERVICE"

STATE = Path("/state")
PUBLIC = Path("/keys/public")
PRIVATE = Path("/keys/private")

DB = STATE / "operations.db"


def public_key(name):

    return serialization.load_pem_public_key(
        (PUBLIC / name).read_bytes()
    )


identity = ResourceIdentity(RESOURCE_ID)

identity.signing_key = (
    serialization.load_pem_private_key(
        (PRIVATE / "signing.pem").read_bytes(),
        password=None
    )
)

identity.encryption_key = (
    serialization.load_pem_private_key(
        (PRIVATE / "encryption.pem").read_bytes(),
        password=None
    )
)

engine = HandoffEngine(
    identity,
    STATE / "handoffs.db"
)

admin_public = public_key("admin_signing.pem")


with closing(sqlite3.connect(DB)) as conn:

    with conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS operations (
                workflow_id TEXT PRIMARY KEY,
                status TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS outbox (
                workflow_id TEXT NOT NULL,
                employee_id TEXT NOT NULL,
                recipient TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL,

                PRIMARY KEY (
                    workflow_id,
                    employee_id
                )
            );
        """)


app = FastAPI(
    title=f"OPAQRA {RESOURCE_ID}"
)


def authorize(ticket):

    try:

        payload = ticket["payload"]

        admin_public.verify(
            bytes.fromhex(ticket["signature"]),
            canonical(payload)
        )

        expected = {
            "protocol": "OPAQRA-WORKFLOW-V1",
            "principal": "AGENT001",
            "department": "Engineering",
            "operation": "prepare_bonus_notifications",
            "bonus_percent": 10
        }

        for key, value in expected.items():

            if payload.get(key) != value:

                raise ValueError(
                    "Workflow policy mismatch"
                )

        now = time.time()

        if not (
            payload["issued_at"]
            <= now
            < payload["expires_at"]
        ):

            raise ValueError(
                "Workflow authorization expired"
            )

        return payload["workflow_id"]

    except (
        InvalidSignature,
        ValueError,
        TypeError,
        KeyError
    ):

        raise HTTPException(
            status_code=403,
            detail="Invalid workflow authorization"
        )


def claim(workflow_id):

    try:

        with closing(sqlite3.connect(DB)) as conn:

            with conn:

                conn.execute(
                    """
                    INSERT INTO operations
                    VALUES (?, 'PROCESSING')
                    """,
                    (workflow_id,)
                )

    except sqlite3.IntegrityError:

        raise HTTPException(
            status_code=409,
            detail="Workflow already processed"
        )


def complete(workflow_id):

    with closing(sqlite3.connect(DB)) as conn:

        with conn:

            conn.execute(
                """
                UPDATE operations
                SET status = 'COMPLETED'
                WHERE workflow_id = ?
                """,
                (workflow_id,)
            )


def seal(recipient, workflow_id, action, payload):

    return engine.seal(
        recipient_id=recipient.upper() + "_SERVICE",
        recipient_public_key=public_key(
            f"{recipient}_encryption.pem"
        ),
        workflow_id=workflow_id,
        action=action,
        payload=payload
    )


def receive(envelope, sender, workflow_id, action):

    try:

        return engine.open(
            envelope=envelope,
            sender_public_key=public_key(
                f"{sender}_signing.pem"
            ),
            expected_sender=sender.upper() + "_SERVICE",
            expected_workflow=workflow_id,
            expected_action=action
        )

    except ValueError:

        raise HTTPException(
            status_code=403,
            detail="Invalid or consumed handoff"
        )


def forward(url, ticket, envelope):

    try:

        response = requests.post(
            url,
            json={
                "ticket": ticket,
                "envelope": envelope
            },
            timeout=15
        )

        response.raise_for_status()

        if response.json() != {
            "status": "completed",
            "notifications": "prepared"
        }:

            raise ValueError("Invalid completion response")

    except (requests.RequestException, ValueError):

        raise HTTPException(
            status_code=502,
            detail="Downstream resource execution failed"
        )


@app.get("/")
def health():

    return {
        "resource": RESOURCE_ID,
        "status": "online"
    }


if ROLE == "hr":

    @app.post("/start")
    def start(body: dict):

        ticket = body["ticket"]

        workflow_id = authorize(ticket)

        claim(workflow_id)

        employees = identify_eligible_employees()

        envelope = seal(
            "payroll",
            workflow_id,
            "calculate_bonus",
            {"employees": employees}
        )

        print("[HR] Encrypted handoff created")

        forward(
            "http://payroll:8102/process",
            ticket,
            envelope
        )

        complete(workflow_id)

        return {
            "status": "completed",
            "notifications": "prepared"
        }


elif ROLE == "payroll":

    @app.post("/process")
    def process(body: dict):

        ticket = body["ticket"]

        workflow_id = authorize(ticket)

        payload = receive(
            body["envelope"],
            "hr",
            workflow_id,
            "calculate_bonus"
        )

        claim(workflow_id)

        bonuses = [
            {
                "employee_id": employee_id,
                "bonus_paise": calculate_bonus(employee_id)
            }

            for employee_id in payload["employees"]
        ]

        print("[PAYROLL] Protected calculation completed")

        envelope = seal(
            "notification",
            workflow_id,
            "prepare_notifications",
            {"bonuses": bonuses}
        )

        forward(
            "http://notification:8103/process",
            ticket,
            envelope
        )

        complete(workflow_id)

        return {
            "status": "completed",
            "notifications": "prepared"
        }


elif ROLE == "notification":

    @app.post("/process")
    def process(body: dict):

        workflow_id = authorize(body["ticket"])

        payload = receive(
            body["envelope"],
            "payroll",
            workflow_id,
            "prepare_notifications"
        )

        claim(workflow_id)

        with closing(sqlite3.connect(DB)) as conn:

            with conn:

                for item in payload["bonuses"]:

                    result = prepare_notification(
                        item["employee_id"],
                        item["bonus_paise"]
                    )

                    conn.execute(
                        """
                        INSERT INTO outbox
                        VALUES (?, ?, ?, ?, 'PENDING')
                        """,
                        (
                            workflow_id,
                            item["employee_id"],
                            result["recipient"],
                            result["message"]
                        )
                    )

                conn.execute(
                    """
                    UPDATE operations
                    SET status = 'COMPLETED'
                    WHERE workflow_id = ?
                    """,
                    (workflow_id,)
                )

        print("[NOTIFICATION] Outbox prepared")

        return {
            "status": "completed",
            "notifications": "prepared"
        }
