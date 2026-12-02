
import time
import logging
import sqlite3

from fastapi import Request
from fastapi.exception_handlers import (
    http_exception_handler
)
from starlette.exceptions import HTTPException

from opaqra_core.trace import SecurityTrace


logger = logging.getLogger("opaqra.trace")


def install_trace(app, resource, db_path):

    trace = SecurityTrace(db_path, resource)

    role = resource.replace(
        "_SERVICE", ""
    ).lower()

    endpoints = {
        f"/stage/{role}/execute",
        "/stage/hr/start",
        "/internal/inbox"
    }

    reasons = {
        "Invalid staged authorization":
            "AUTHORIZATION_REJECTED",

        "Invalid, expired or consumed reference":
            "REFERENCE_REJECTED",

        "Stage already initialized":
            "DUPLICATE_INITIALIZATION",

        "Resource operation budget exhausted":
            "BUDGET_EXHAUSTED"
    }

    @app.exception_handler(HTTPException)
    async def capture_error(request, exc):

        detail = exc.detail

        if isinstance(detail, str):

            request.state.trace_reason = (
                reasons.get(detail)
            )

        return await http_exception_handler(
            request,
            exc
        )

    @app.middleware("http")
    async def security_trace(
        request: Request,
        call_next
    ):

        endpoint = request.url.path

        if (
            request.method != "POST"
            or endpoint not in endpoints
        ):

            return await call_next(request)

        started = time.perf_counter()

        status = 500

        event = "RESOURCE_ERROR"

        try:

            response = await call_next(request)

            status = response.status_code

            explicit_reason = getattr(
                request.state,
                "trace_reason",
                None
            )

            if explicit_reason:

                event = explicit_reason

            elif status == 200:

                if endpoint.endswith("/start"):

                    event = "REFERENCE_ISSUED"

                elif endpoint == "/internal/inbox":

                    event = "HANDOFF_ACCEPTED"

                else:

                    event = "STAGE_COMPLETED"

            elif status == 401:

                event = "PROOF_REJECTED"

            elif status == 403:

                event = "ACCESS_REJECTED"

            elif status == 409:

                event = "STATE_CONFLICT"

            elif status == 429:

                event = "BUDGET_EXHAUSTED"

            elif status == 502:

                event = "EXECUTION_UNCONFIRMED"

            elif status >= 500:

                event = "RESOURCE_ERROR"

            else:

                event = "REQUEST_REJECTED"

            return response

        finally:

            elapsed = (
                time.perf_counter() - started
            ) * 1000

            try:

                trace.record(
                    event,
                    endpoint,
                    status,
                    elapsed
                )

            except sqlite3.Error:

                logger.error(
                    "Security event persistence failed"
                )
