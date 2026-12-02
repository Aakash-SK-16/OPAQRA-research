
import json
import time
import hmac
import re
import sys
import sqlite3
import subprocess
import threading

from pathlib import Path
from contextlib import closing

from fastapi import FastAPI, HTTPException, Header


ROOT = Path(__file__).resolve().parent.parent

LAB = ROOT / ".opaqra_lab"

TICKET = LAB / "workflow_ticket.json"
TOKEN = LAB / "operator_token"

DB = LAB / "execution_history.db"

LOCK = threading.Lock()

PROMPT = (
    "Identify eligible Engineering employees, "
    "calculate their 10% bonuses and prepare "
    "their notifications."
)


with closing(sqlite3.connect(DB)) as conn:
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS executions (
                workflow_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                started_at REAL NOT NULL,
                finished_at REAL,
                inference_ms REAL,
                resource_ms REAL,
                total_ms REAL
            )
        """)


app = FastAPI(
    title="OPAQRA Execution API",
    version="0.1.0"
)


def authenticate(token):

    expected = TOKEN.read_text().strip()

    if not token or not hmac.compare_digest(
        token, expected
    ):

        raise HTTPException(
            status_code=401,
            detail="Invalid operator authorization"
        )


def claim(workflow_id):

    try:

        with closing(sqlite3.connect(DB)) as conn:
            with conn:

                conn.execute("""
                    INSERT INTO executions (
                        workflow_id,
                        status,
                        started_at
                    )
                    VALUES (?, ?, ?)
                """, (
                    workflow_id,
                    "PROCESSING",
                    time.time()
                ))

    except sqlite3.IntegrityError:

        raise HTTPException(
            status_code=409,
            detail="Execution already attempted"
        )


def update(workflow_id, status, metrics=None):

    metrics = metrics or {}

    with closing(sqlite3.connect(DB)) as conn:
        with conn:

            conn.execute("""
                UPDATE executions
                SET status = ?,
                    finished_at = ?,
                    inference_ms = ?,
                    resource_ms = ?,
                    total_ms = ?
                WHERE workflow_id = ?
            """, (
                status,
                time.time(),
                metrics.get("inference_ms"),
                metrics.get("resource_ms"),
                metrics.get("total_ms"),
                workflow_id
            ))


def extract_metric(output, label):

    match = re.search(
        re.escape(label) + r":\s*([\d.]+)\s*ms",
        output
    )

    return float(match.group(1)) if match else None


@app.get("/")
def health():

    return {
        "service": "OPAQRA Execution",
        "status": "online",
        "mode": "authorized local execution"
    }


@app.post("/api/execute")
def execute(
    x_operator_token: str = Header(default="")
):

    authenticate(x_operator_token)

    if not LOCK.acquire(blocking=False):

        raise HTTPException(
            status_code=409,
            detail="Another execution is in progress"
        )

    try:

        try:

            ticket = json.loads(TICKET.read_text())
            payload = ticket["payload"]

            workflow_id = payload["workflow_id"]

            if payload["expires_at"] <= time.time():

                raise HTTPException(
                    status_code=403,
                    detail="Workflow authorization expired"
                )

            if not payload.get("agent_key_fingerprint"):

                raise HTTPException(
                    status_code=403,
                    detail="Agent-bound authorization required"
                )

        except (OSError, ValueError, KeyError, TypeError):

            raise HTTPException(
                status_code=403,
                detail="Approved workflow ticket unavailable"
            )

        claim(workflow_id)

        try:

            process = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "agents.distributed_agent"
                ],
                input=PROMPT + "\nyes\n",
                text=True,
                capture_output=True,
                cwd=ROOT,
                timeout=240
            )

        except (subprocess.TimeoutExpired, OSError):

            update(workflow_id, "UNCONFIRMED")

            raise HTTPException(
                status_code=502,
                detail=(
                    "Execution interrupted. Verify resource "
                    "ledgers before attempting another workflow."
                )
            )

        output = process.stdout

        metrics = {
            "inference_ms": extract_metric(
                output, "Total AI inference"
            ),
            "resource_ms": extract_metric(
                output, "Protected API execution"
            ),
            "total_ms": extract_metric(
                output, "End-to-end execution"
            )
        }

        completed = (
            process.returncode == 0
            and "OPAQRA - DISTRIBUTED WORKFLOW COMPLETED"
            in output
            and all(
                value is not None
                for value in metrics.values()
            )
        )

        # Verify the actual HR completion ledger
        # without reading confidential employee data.

        if completed:

            ledger_path = (
                ROOT
                / "deployment"
                / "flow-state"
                / "hr"
                / "operations.db"
            )

            try:

                with closing(sqlite3.connect(
                    f"file:{ledger_path}?mode=ro",
                    uri=True
                )) as conn:

                    row = conn.execute("""
                        SELECT status FROM operations
                        WHERE workflow_id = ?
                    """, (workflow_id,)).fetchone()

                completed = row == ("COMPLETED",)

            except sqlite3.Error:

                completed = False

        if not completed:

            update(workflow_id, "UNCONFIRMED", metrics)

            raise HTTPException(
                status_code=502,
                detail="Workflow completion could not be verified"
            )

        update(workflow_id, "COMPLETED", metrics)

        return {
            "status": "completed",
            "notifications": "prepared",
            "reference_status": "consumed",
            "metrics": metrics
        }

    finally:

        LOCK.release()


@app.get("/api/history")
def history(
    x_operator_token: str = Header(default="")
):

    authenticate(x_operator_token)

    with closing(sqlite3.connect(DB)) as conn:

        conn.row_factory = sqlite3.Row

        rows = conn.execute("""
            SELECT status,
                   started_at,
                   finished_at,
                   inference_ms,
                   resource_ms,
                   total_ms
            FROM executions
            ORDER BY started_at DESC
            LIMIT 50
        """).fetchall()

    return {
        "executions": [
            dict(row) for row in rows
        ]
    }
