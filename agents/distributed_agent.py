
import json
import time

from pathlib import Path

import ollama
import requests

from sdk.workflow_client import WorkflowClient


ROOT = Path(__file__).resolve().parent.parent

TICKET_PATH = (
    ROOT / ".opaqra_lab/workflow_ticket.json"
)

MODEL = "qwen3:4b"


def run_workflow(prompt):

    ticket = json.loads(
        TICKET_PATH.read_text()
    )

    if time.time() >= ticket["payload"]["expires_at"]:

        print("Workflow authorization expired.")
        return

    client = WorkflowClient(ticket)

    issued_reference = None
    workflow_completed = False

    inference_ms = 0
    resource_ms = 0

    def request_workflow_reference() -> dict:
        """
        Request a single-use opaque reference for the
        administrator-approved Engineering bonus workflow.
        """

        nonlocal issued_reference
        nonlocal resource_ms

        if issued_reference is not None:

            return {
                "error": "Reference already issued"
            }

        started = time.perf_counter()

        status, result = client.request_reference()

        resource_ms += (
            time.perf_counter() - started
        ) * 1000

        if status != 200:

            return {
                "error": result.get(
                    "detail",
                    "Reference request rejected"
                ),
                "status_code": status
            }

        issued_reference = result["reference"]

        return result


    def execute_protected_workflow(
        reference: str
    ) -> dict:
        """
        Execute the authorized Engineering bonus workflow
        using the exact reference returned by
        request_workflow_reference.
        """

        nonlocal workflow_completed
        nonlocal resource_ms

        if (
            issued_reference is None
            or reference != issued_reference
        ):

            return {
                "error": "Invalid workflow reference"
            }

        if workflow_completed:

            return {
                "error": "Workflow already completed"
            }

        started = time.perf_counter()

        status, result = client.execute(reference)

        resource_ms += (
            time.perf_counter() - started
        ) * 1000

        if status != 200:

            return {
                "error": result.get(
                    "detail",
                    "Workflow rejected"
                ),
                "status_code": status
            }

        workflow_completed = (
            result.get("status") == "completed"
            and result.get("notifications") == "prepared"
            and result.get("reference_status") == "consumed"
        )

        return result


    tools = {
        "request_workflow_reference":
            request_workflow_reference,

        "execute_protected_workflow":
            execute_protected_workflow
    }

    messages = [
        {
            "role": "system",
            "content": (
                "You are OPAQRA, a protected enterprise "
                "workflow orchestrator. "

                "The only authorized operation is "
                "identifying eligible Engineering employees, "
                "calculating their fixed 10 percent bonuses "
                "and preparing notifications. "

                "If the request matches this operation, "
                "first call request_workflow_reference. "

                "Then call execute_protected_workflow "
                "using the exact returned reference. "

                "Call one tool at a time. "

                "Never invent references, employee records, "
                "salary values or execution results. "

                "Reject requests outside the approved scope. "
                "Notifications are prepared, not delivered. "
                "Stop if a tool returns an error."
            )
        },
        {
            "role": "user",
            "content": prompt
        }
    ]

    total_start = time.perf_counter()

    for step in range(5):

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

        print(
            "AI inference:",
            round(elapsed, 3),
            "ms"
        )

        messages.append(response.message)

        calls = response.message.tool_calls

        if not calls:

            print("\n[NO VERIFIED EXECUTION]")
            print(
                "The model did not request "
                "an authorized tool."
            )

            return

        if len(calls) != 1:

            print("Multiple simultaneous tools rejected.")
            return

        call = calls[0]

        name = call.function.name
        arguments = call.function.arguments

        print("\n[AI TOOL CALL]")
        print("Function:", name)

        if name not in tools:

            print("Unknown tool rejected.")
            return

        result = tools[name](**arguments)

        display = dict(result)

        if "reference" in display:

            display["reference"] = (
                display["reference"][:25] + "..."
            )

        print("\n[PROTECTED RESOURCE RESPONSE]")
        print(json.dumps(display, indent=2))

        messages.append({
            "role": "tool",
            "tool_name": name,
            "content": json.dumps(result)
        })

        if "error" in result:

            print("\n[WORKFLOW REJECTED]")
            return

        if workflow_completed:

            total_ms = (
                time.perf_counter() - total_start
            ) * 1000

            print("\n" + "=" * 60)
            print("OPAQRA - DISTRIBUTED WORKFLOW COMPLETED")
            print("=" * 60)

            print("HR processing: Completed")
            print("Payroll processing: Completed")
            print("Notifications: Prepared")
            print("Workflow reference: Consumed")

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

    print("Maximum execution steps reached.")


if __name__ == "__main__":

    print("=" * 60)
    print("OPAQRA - AUTONOMOUS ENTERPRISE AGENT")
    print("Compute without revealing.")
    print("=" * 60)

    print("Model:", MODEL)
    print("Mode: Secure distributed execution")
    print("Resources: HR, Payroll, Notification")

    try:

        prompt = input("\nYou: ").strip()

        if prompt.lower() != "exit" and prompt:

            print("\nAdministrator-approved operation:")
            print("Department: Engineering")
            print("Bonus percentage: 10%")
            print("Action: Prepare notifications only")

            confirmation = input(
                "\nAuthorize this test execution? [yes/no]: "
            ).strip().lower()

            if confirmation == "yes":

                run_workflow(prompt)

            else:

                print("Execution cancelled.")

    except KeyboardInterrupt:

        print("\nAgent stopped.")

    except requests.RequestException:

        print("\nResource communication failed.")
        print("Verify workflow status before retrying.")

    except Exception as error:

        print("\nExecution stopped:", type(error).__name__)
