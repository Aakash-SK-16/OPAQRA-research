
import sqlite3
import time

from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter, Query


ROOT = Path(__file__).resolve().parent.parent

STATE = ROOT / "deployment/stage-state"

router = APIRouter()

ROLES = ["hr", "payroll", "notification"]


@router.get("/api/trace")
def trace_events(
    resource: str = "all",
    limit: int = Query(100, ge=1, le=200)
):

    started = time.perf_counter()

    events = []
    available = []

    totals = {
        "total_events": 0,
        "successful_requests": 0,
        "rejected_requests": 0,
        "resource_errors": 0
    }

    selected = [
        role for role in ROLES
        if resource in ("all", role)
    ]

    for role in selected:

        path = STATE / role / "security_trace.db"

        try:

            with closing(sqlite3.connect(
                f"{path.as_uri()}?mode=ro",
                uri=True,
                timeout=3
            )) as conn:

                conn.row_factory = sqlite3.Row

                conn.execute("PRAGMA query_only=ON")
                conn.execute("BEGIN")

                rows = conn.execute("""
                    SELECT
                        event_id,
                        resource,
                        event_type,
                        endpoint,
                        http_status,
                        latency_ms,
                        recorded_at
                    FROM security_events
                    ORDER BY recorded_at DESC
                    LIMIT ?
                """, (limit,)).fetchall()

                counts = conn.execute("""
                    SELECT
                        COUNT(*) AS total_events,

                        COALESCE(SUM(
                            CASE WHEN http_status
                            BETWEEN 200 AND 299
                            THEN 1 ELSE 0 END
                        ), 0) AS successful_requests,

                        COALESCE(SUM(
                            CASE WHEN http_status
                            BETWEEN 400 AND 499
                            THEN 1 ELSE 0 END
                        ), 0) AS rejected_requests,

                        COALESCE(SUM(
                            CASE WHEN http_status >= 500
                            THEN 1 ELSE 0 END
                        ), 0) AS resource_errors

                    FROM security_events
                """).fetchone()

                events.extend(
                    dict(row) for row in rows
                )

                for key in totals:

                    totals[key] += counts[key]

                available.append(role)

        except sqlite3.Error:

            continue

    events.sort(
        key=lambda event: event["recorded_at"],
        reverse=True
    )

    return {
        "project": "OPAQRA",
        "module": "Trace",

        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),

        "available_registries": available,

        "complete_snapshot": (
            bool(selected)
            and len(available) == len(selected)
        ),

        "summary": totals,

        "events": events[:limit],

        "collection_time_ms": round(
            (time.perf_counter() - started) * 1000,
            3
        )
    }
