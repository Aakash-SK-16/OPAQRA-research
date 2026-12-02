import os

import json
import time
from pathlib import Path

import ollama

from sdk.secure_client import SecureOpaqraClient as OpaqraClient


ROOT = Path(__file__).resolve().parent.parent

CAPABILITY_FILE = (
    ROOT / ".opaqra_lab/capabilities.json"
)

capabilities = json.loads(
    CAPABILITY_FILE.read_text()
)

available_capabilities = iter(capabilities)


def execute_task(prompt, capability):

    client = OpaqraClient(capability)

    started = time.monotonic()

    generated_reference = None

    # AI Tool 1
    def request_salary_reference(employee_id: str) -> dict:
        """Request a protected salary reference for an employee."""

        nonlocal generated_reference

        result = client.generate_reference(employee_id)

        if "reference" in result:
            generated_reference = result["reference"]

        return result

    # AI Tool 2
    def verify_bonus_eligibility(reference: str) -> dict:
        """Check bonus eligibility using the issued reference."""

        if reference != generated_reference:
            return {
                "error": "Reference not issued in this task"
            }

        return client.execute(reference)

    available_tools = {
        "request_salary_reference":
            request_salary_reference,

        "verify_bonus_eligibility":
            verify_bonus_eligibility
    }

    messages = [
        {
            "role": "system",
            "content": (
                "You are the OPAQRA enterprise assistant. "
                "You can check employee bonus eligibility. "
                "First request a salary reference using "
                "the employee ID supplied by the user. "
                "Then call verify_bonus_eligibility "
                "using the returned reference exactly. "
                "Never invent a reference or salary. "
                "If a tool returns an error, report it."
            )
        },
        {
            "role": "user",
            "content": prompt
        }
    ]

    print("\n[OPERATION INITIATED]")
    print("Operation ID:", client.operation_id)

    print("\n[AUTHORIZATION]")
    print("Administrator-issued capability loaded")
    print("Approved employee:", client.employee_id)

    for step in range(5):

        print("\n[AI PROCESSING]")

        response = ollama.chat(
            model="qwen3:4b",
            messages=messages,
            tools=list(available_tools.values()),
            think=False,
            keep_alive="10m"
        )

        messages.append(response.message)

        if not response.message.tool_calls:

            print("\n[OPERATION NOT COMPLETED]")
            print("No verified computation was returned.")
            return

        for call in response.message.tool_calls:

            name = call.function.name
            arguments = call.function.arguments

            print("\n[AI TOOL CALL]")
            print("Function:", name)

            if name not in available_tools:

                print("Unknown tool rejected.")
                return

            try:

                result = available_tools[name](
                    **arguments
                )

            except Exception as error:

                print("Tool execution failed:", error)
                return

            print("\n[RESOURCE API RESPONSE]")

            # Avoid printing complete live references
            display = dict(result)

            if "reference" in display:

                display["reference"] = (
                    display["reference"][:16] + "..."
                )

            print(json.dumps(display, indent=2))

            messages.append({
                "role": "tool",
                "tool_name": name,
                "content": json.dumps(result)
            })

            if "error" in result:

                print("\n[OPERATION REJECTED]")
                print(result["error"])
                return

            if (
                name == "verify_bonus_eligibility"
                and "eligible" in result
            ):

                elapsed = time.monotonic() - started

                print("\n" + "=" * 55)
                print("OPAQRA - OPERATION COMPLETED")
                print("=" * 55)

                print("Employee:", client.employee_id)
                print("Eligible:", result["eligible"])

                print(
                    "Reference status:",
                    result["reference_status"]
                )

                print(
                    "Raw salary disclosed:",
                    result["raw_salary_disclosed"]
                )

                print(
                    "Total execution time:",
                    round(elapsed, 2),
                    "seconds"
                )

                return

    print("\nMaximum execution steps reached.")


print("=" * 55)
print("OPAQRA - DISTRIBUTED AI EXECUTION")
print("Model: Qwen3:4b")
print("Mode: Cryptographically authenticated execution")
print("Resource:", os.getenv("OPAQRA_RESOURCE_URL", "http://127.0.0.1:8001"))
print("=" * 55)

try:

    while True:

        prompt = input("\nYou: ").strip()

        if prompt.lower() == "exit":
            break

        if not prompt:
            continue

        capability = next(
            available_capabilities,
            None
        )

        if capability is None:

            print("No unused capabilities available.")
            print("Administrator approval required.")
            break

        if (
            time.time()
            >= capability["payload"]["expires_at"]
        ):

            print("Capability expired.")
            break

        execute_task(prompt, capability)

except KeyboardInterrupt:
    print("\nAgent stopped.")

print("\nOPAQRA session closed.")
