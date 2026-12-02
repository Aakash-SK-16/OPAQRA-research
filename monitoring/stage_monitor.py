
import time
import sqlite3

from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter


ROOT = Path(__file__).resolve().parent.parent

STATE = ROOT / "deployment/stage-state"

router = APIRouter()

ROLES = [
    "hr",
    "payroll",
    "notification"
]


def collect_resource(role):

    database = STATE / role / "stages.db"

    result = {
        "resource": role,
        "registry_available": False,
        "issued": None,
        "ready": None,
        "processing": None,
        "completed": None,
        "expired": None,
        "unconfirmed": None
    }

    try:

        with closing(sqlite3.connect(
            f"{database.as_uri()}?mode=ro",
            uri=True,
            timeout=3
        )) as conn:

            conn.execute("PRAGMA query_only=ON")

            conn.execute("BEGIN")

            rows = conn.execute("""
                SELECT status, COUNT(*)
                FROM stages
                GROUP BY status
            """).fetchall()

            counts = dict(rows)

            expired = conn.execute("""
                SELECT COUNT(*)
                FROM stages
                WHERE status = 'READY'
                  AND expires_at <= ?
            """, (time.time(),)).fetchone()[0]

            ready = counts.get("READY", 0) - expired

            result.update({
                "registry_available": True,
                "issued": sum(counts.values()),
                "ready": ready,
                "processing": counts.get(
                    "PROCESSING", 0
                ),
                "completed": counts.get(
                    "COMPLETED", 0
                ),
                "expired": expired,
                "unconfirmed": counts.get(
                    "UNCONFIRMED", 0
                )
            })

            if role == "notification":

                result["pending_notifications"] = (
                    conn.execute("""
                        SELECT COUNT(*)
                        FROM outbox
                        WHERE status = 'PENDING'
                    """).fetchone()[0]
                )

    except sqlite3.Error:

        result["registry_available"] = False

    return result


@router.get("/api/stages")
def stages():

    started = time.perf_counter()

    resources = [
        collect_resource(role)
        for role in ROLES
    ]

    available = [
        item for item in resources
        if item["registry_available"]
    ]

    complete_snapshot = (
        len(available) == len(ROLES)
    )

    def total(field):

        if not complete_snapshot:
            return None

        return sum(
            item[field]
            for item in available
        )

    return {
        "project": "OPAQRA",
        "architecture": "resource-owned stages",
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),

        "resources": resources,

        "summary": {
            "total_resources": len(ROLES),
            "available_registries": len(available),
            "issued_references": total("issued"),
            "ready_references": total("ready"),
            "completed_stages": total("completed"),
            "processing_stages": total("processing"),
            "expired_references": total("expired"),
            "unconfirmed_stages": total("unconfirmed")
        },

        "collection_time_ms": round(
            (time.perf_counter() - started) * 1000,
            3
        )
    }
