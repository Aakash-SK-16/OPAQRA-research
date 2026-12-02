
import json
import time

from pathlib import Path

import ollama
import requests

from sdk.staged_client import StagedWorkflowClient


ROOT = Path(__file__).resolve().parent.parent

MODEL = "qwen3:4b"

TICKET_PATH = (
    ROOT / ".opaqra_lab/staged_workflow_ticket.json"
)


def run_workflow(prompt):

    ticket = json.loads(TICKET_PATH.read_text())

    if time.time() >= ticket["payload"]["expires_at"]:

        print("Authorization expired.")
        return

    client = StagedWorkflowClient(ticket)

    current_reference = None
    current_stage = "START"

    references = set()

    inference_ms = 0
    resource_ms = 0

    stage_metrics = []

    total_start = time.perf_counter()

    def invoke(expected_stage, operation, reference=None):

        nonlocal current_reference
        nonlocal current_stage
        nonlocal resource_ms

        if current_stage != expected_stage:

            return {
                "error": "Invalid workflow transition"
            }

        if expected_stage != "START":

            if reference != current_reference:

                return {
                    "error": "Incorrect stage reference"
                }

        started = time.perf_counter()

        if expected_stage == "START":

            status, result = operation()

        else:

            status, result = operation(reference)

        elapsed = (
            time.perf_counter() - started
        ) * 1000

        resource_ms += elapsed

        stage_metrics.append({
            "stage": expected_stage,
            "http_status": status,
            "latency_ms": round(elapsed, 3)
        })

        if status != 200:

            print("Resource rejection HTTP:", status)

            detail = result.get("detail")

            allowed_details = {
                "Invalid staged authorization",
                "Invalid, expired or consumed reference",
                "Stage already initialized",
                "Missing or malformed proof"
            }

            if isinstance(detail, str) and detail in allowed_details:
                print("Resource rejection reason:", detail)
            else:
                print("Resource rejection reason: Unclassified")

            return {
                "error": "Protected resource rejected operation",
                "status_code": status
            }

        expected_next = {
            "START": "HR",
            "HR": "PAYROLL",
            "PAYROLL": "NOTIFICATION",
            "NOTIFICATION": "COMPLETED"
        }[expected_stage]

        if result.get("stage") != expected_next:

            return {
                "error": "Unexpected resource response"
            }

        if expected_stage != "START":

            if result.get("reference_status") != "consumed":

                return {
                    "error": "Reference consumption unverified"
                }

        if expected_next == "COMPLETED":

            if (
                result.get("status") != "completed"
                or result.get("notifications") != "prepared"
            ):

                return {
                    "error": "Completion could not be verified"
                }

            current_reference = None
            current_stage = "COMPLETED"

            return {
                "stage": "COMPLETED",
                "status": "completed",
                "notifications": "prepared",
                "reference_status": "consumed"
            }

        new_reference = result.get("reference")

        expected_resource = expected_next + "_SERVICE"

        if result.get("resource") != expected_resource:

            return {
                "error": "Resource identity mismatch"
            }

        if (
            not isinstance(new_reference, str)
            or not new_reference.startswith("opq_stage_")
            or new_reference in references
        ):

            return {
                "error": "Reference rotation failed"
            }

        references.add(new_reference)

        current_reference = new_reference
        current_stage = expected_next

        # Only allow approved fields into model context.
        return {
            "reference": new_reference,
            "stage": expected_next,
            "resource": expected_resource
        }

    def request_hr_reference() -> dict:
        """
        Initialize the administrator-approved
        Engineering bonus workflow.
        """

        return invoke(
            "START",
            client.start
        )

    def identify_eligible_employees(reference: str) -> dict:
        """
        Execute HR eligibility processing using
        the current HR reference.
        """

        return invoke(
            "HR",
            client.execute_hr,
            reference
        )

    def calculate_protected_bonuses(reference: str) -> dict:
        """
        Calculate approved bonuses using
        the current Payroll reference.
        """

        return invoke(
            "PAYROLL",
            client.execute_payroll,
            reference
        )

    def prepare_protected_notifications(reference: str) -> dict:
        """
        Prepare confidential notifications using
        the current Notification reference.
        """

        return invoke(
            "NOTIFICATION",
            client.execute_notification,
            reference
        )

    tools = {
        "request_hr_reference":
            request_hr_reference,

        "identify_eligible_employees":
            identify_eligible_employees,

        "calculate_protected_bonuses":
            calculate_protected_bonuses,

        "prepare_protected_notifications":
            prepare_protected_notifications
    }

    messages = [
        {
            "role": "system",
            "content": (
                "You are the OPAQRA workflow orchestrator. "
                "Your only authorized workflow is to identify "
                "eligible Engineering employees, calculate "
                "fixed 10 percent bonuses and prepare "
                "notifications. "

                "Call these tools in this order: "
                "request_hr_reference, "
                "identify_eligible_employees, "
                "calculate_protected_bonuses, "
                "prepare_protected_notifications. "

                "Call exactly one tool at a time. "
                "Always use the exact latest reference. "
                "Never reuse an old reference. "
                "Never invent employee information. "
                "Stop on any error. "
                "Reject requests outside the approved scope."
            )
        },
        {
            "role": "user",
            "content": prompt
        }
    ]

    for step in range(6):

        if time.time() >= ticket["payload"]["expires_at"]:

            print("Authorization expired during execution.")
            return

        print(f"\n[AI PROCESSING - STEP {step + 1}]")

        started = time.perf_counter()

        response = ollama.chat(
            model=MODEL,
            messages=messages,
            tools=list(tools.values()),
            think=False,
            keep_alive="10m",
            options={
                "temperature": 0,
                "num_ctx": 4096
            }
        )

        elapsed = (
            time.perf_counter() - started
        ) * 1000

        inference_ms += elapsed

        print("AI inference:", round(elapsed, 3), "ms")

        messages.append(response.message)

        calls = response.message.tool_calls

        if not calls or len(calls) != 1:

            print("No valid single tool call.")
            return

        call = calls[0]

        name = call.function.name
        arguments = call.function.arguments

        if name not in tools:

            print("Unknown tool rejected.")
            return

        print("Selected tool:", name)

        try:

            result = tools[name](**arguments)

        except TypeError:

            print("Invalid tool arguments rejected.")
            return

        display = dict(result)

        if "reference" in display:

            display["reference"] = (
                display["reference"][:25] + "..."
            )

        print("\n[PROTECTED RESPONSE]")
        print(json.dumps(display, indent=2))

        messages.append({
            "role": "tool",
            "tool_name": name,
            "content": json.dumps(result)
        })

        if "error" in result:

            print("Workflow stopped.")
            return

        if current_stage == "COMPLETED":

            total_ms = (
                time.perf_counter() - total_start
            ) * 1000

            assert len(references) == 3

            print("\n" + "=" * 60)
            print("OPAQRA - STAGED AI WORKFLOW COMPLETED")
            print("=" * 60)

            print("Unique references:", len(references))
            print("HR: Completed")
            print("Payroll: Completed")
            print("Notification: Prepared")

            print("\n[STAGE PERFORMANCE]")

            for metric in stage_metrics:
                print(json.dumps(metric))

            print("\n[PERFORMANCE METRICS]")

            print(
                "Total AI inference:",
                round(inference_ms, 3),
                "ms"
            )

            print(
                "Protected API execution:",
                round(resource_ms, 3),
                "ms"
            )

            print(
                "End-to-end execution:",
                round(total_ms, 3),
                "ms"
            )

            return

    print("Maximum AI steps reached.")


if __name__ == "__main__":

    print("=" * 60)
    print("OPAQRA - RESOURCE-OWNED AI EXECUTION")
    print("=" * 60)

    print("Model:", MODEL)
    print("Mode: Staged distributed execution")
    print("Resources: HR, Payroll, Notification")

    try:

        prompt = input("\nYou: ").strip()

        if prompt:

            print("\nApproved synthetic workflow:")
            print("Department: Engineering")
            print("Bonus: 10%")
            print("Notifications: Prepare only")

            approval = input(
                "\nApprove test execution? [yes/no]: "
            ).strip().lower()

            if approval == "yes":

                run_workflow(prompt)

            else:

                print("Execution cancelled.")

    except KeyboardInterrupt:

        print("\nExecution interrupted.")
        print("Inspect resource ledgers before retrying.")

    except requests.RequestException:

        print("Resource communication failed.")
        print("Inspect resource ledgers before retrying.")

    except Exception as error:

        print("Execution stopped:", type(error).__name__)
