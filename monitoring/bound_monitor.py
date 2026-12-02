
import time
import math
import sqlite3

from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone

from fastapi import APIRouter

from opaqra_core.stage_bound import BoundedStageRegistry


ROOT = Path(__file__).resolve().parent.parent

STATE = ROOT / "deployment/stage-state"

router = APIRouter()

PRINCIPAL = "AGENT001"

LIMIT = BoundedStageRegistry.LIMIT

WINDOW = BoundedStageRegistry.WINDOW_SECONDS

POLICIES = BoundedStageRegistry.POLICY

ROLES = ["hr", "payroll", "notification"]


def collect_budget(role, now):

    resource = role.upper() + "_SERVICE"

    action = POLICIES[resource]

    path = STATE / role / "stages.db"

    result = {
        "resource": role,
        "action": action,
        "available": False,
        "limit": LIMIT,
        "used": None,
        "remaining": None,
        "lifetime_admissions": None,
        "next_recovery_seconds": None,
        "full_recovery_seconds": None,
        "status": "unavailable"
    }

    try:

        with closing(sqlite3.connect(
            f"{path.as_uri()}?mode=ro",
            uri=True,
            timeout=3
        )) as conn:

            conn.execute("PRAGMA query_only=ON")
            conn.execute("BEGIN")

            rows = conn.execute("""
                SELECT admitted_at
                FROM bound_admissions
                WHERE principal = ?
                  AND resource = ?
                  AND action = ?
                  AND admitted_at > ?
                ORDER BY admitted_at
            """, (
                PRINCIPAL,
                resource,
                action,
                now - WINDOW
            )).fetchall()

            lifetime = conn.execute("""
                SELECT COUNT(*)
                FROM bound_admissions
                WHERE principal = ?
                  AND resource = ?
                  AND action = ?
            """, (
                PRINCIPAL,
                resource,
                action
            )).fetchone()[0]

            used = len(rows)

            remaining = max(0, LIMIT - used)

            recovery = [
                max(
                    0,
                    math.ceil(row[0] + WINDOW - now)
                )
                for row in rows
            ]

            result.update({
                "available": True,
                "used": used,
                "remaining": remaining,
                "lifetime_admissions": lifetime,
                "next_recovery_seconds":
                    min(recovery, default=0),
                "full_recovery_seconds":
                    max(recovery, default=0),
                "status":
                    "exhausted" if remaining == 0
                    else "available"
            })

    except sqlite3.Error:

        return result

    return result


@router.get("/api/bound")
def bound():

    started = time.perf_counter()

    now = time.time()

    resources = [
        collect_budget(role, now)
        for role in ROLES
    ]

    available = [
        item for item in resources
        if item["available"]
    ]

    complete = len(available) == len(ROLES)

    def total(field):

        if not complete:
            return None

        return sum(
            item[field]
            for item in available
        )

    return {
        "project": "OPAQRA",
        "module": "Distributed Bound",

        "timestamp": datetime.fromtimestamp(
            now,
            timezone.utc
        ).isoformat(),

        "policy": {
            "principal": PRINCIPAL,
            "limit_per_resource": LIMIT,
            "window_seconds": WINDOW,
            "type": "resource-local operation quota"
        },

        "resources": resources,

        "summary": {
            "available_registries": len(available),
            "total_resources": len(ROLES),
            "active_admissions": total("used"),
            "remaining_capacity": total("remaining"),
            "lifetime_admissions":
                total("lifetime_admissions"),

            "exhausted_resources":
                sum(
                    item["status"] == "exhausted"
                    for item in available
                ) if complete else None
        },

        "collection_time_ms": round(
            (time.perf_counter() - started) * 1000,
            3
        )
    }
