
import json

from pathlib import Path
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException


ROOT = Path(__file__).resolve().parent.parent

SNAPSHOT = (
    ROOT / "deployment/telemetry/snapshot.json"
)

app = FastAPI(
    title="OPAQRA Lens",
    description="Sanitized resource telemetry",
    version="0.1.0"
)


def load_snapshot():

    try:

        data = json.loads(
            SNAPSHOT.read_text()
        )

        timestamp = datetime.fromisoformat(
            data["timestamp"]
        )

        age = (
            datetime.now(timezone.utc)
            - timestamp
        ).total_seconds()

        data["snapshot_age_seconds"] = round(
            age,
            2
        )

        data["stale"] = age > 20

        return data

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError
    ):

        raise HTTPException(
            status_code=503,
            detail="Telemetry unavailable"
        )


@app.get("/")
def health():

    return {
        "service": "OPAQRA Lens",
        "status": "online",
        "mode": "read-only monitoring"
    }


@app.get("/api/overview")
def overview():

    return load_snapshot()


@app.get("/api/resources")
def resources():

    snapshot = load_snapshot()

    return {
        "timestamp": snapshot["timestamp"],
        "stale": snapshot["stale"],
        "resources": snapshot["resources"]
    }


@app.get("/api/references")
def references():

    snapshot = load_snapshot()

    return {
        "timestamp": snapshot["timestamp"],
        "stale": snapshot["stale"],
        "references": snapshot["references"]
    }



from monitoring.stage_monitor import router as stage_router

app.include_router(stage_router)


from monitoring.bound_monitor import router as bound_router

app.include_router(bound_router)


from monitoring.trace_monitor import router as trace_router

app.include_router(trace_router)

from monitoring.recover_ledger_monitor import router as recover_ledger_router
app.include_router(recover_ledger_router)

from monitoring.benchmark_monitor import router as benchmark_router
app.include_router(benchmark_router)
