
import copy
import json
import time

from pathlib import Path

import requests


URL = "http://127.0.0.1:8101/start"

ticket = json.loads(
    Path(
        ".opaqra_lab/workflow_ticket.json"
    ).read_text()
)


def test(title, submitted_ticket, expected):

    print(f"\n[{title}]")

    start = time.perf_counter()

    response = requests.post(
        URL,
        json={"ticket": submitted_ticket},
        timeout=40
    )

    elapsed = (
        time.perf_counter() - start
    ) * 1000

    print("HTTP:", response.status_code)
    print("Response:", response.json())
    print("Latency:", round(elapsed, 3), "ms")

    assert response.status_code == expected

    print("TEST PASSED")

    return response.json()


print("=" * 60)
print("OPAQRA - DISTRIBUTED ENTERPRISE WORKFLOW")
print("=" * 60)


tampered = copy.deepcopy(ticket)

tampered["payload"]["bonus_percent"] = 100

test(
    "TAMPERED WORKFLOW AUTHORIZATION",
    tampered,
    403
)


result = test(
    "AUTHORIZED DISTRIBUTED EXECUTION",
    ticket,
    200
)

assert result == {
    "status": "completed",
    "notifications": "prepared"
}


test(
    "DUPLICATE WORKFLOW EXECUTION",
    ticket,
    409
)


print("\n" + "=" * 60)
print("ALL 3 DISTRIBUTED WORKFLOW TESTS PASSED")
print("=" * 60)
