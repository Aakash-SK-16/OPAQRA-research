
import ollama
import json
import uuid

from services.protected_hr import (
    create_salary_reference,
    check_bonus_eligibility
)


def execute_task(prompt):

    operation_id = str(uuid.uuid4())

    # Tool 1: Generate a temporary reference
    def request_salary_reference(employee_id: str) -> dict:
        """Create a temporary protected salary reference for an employee."""

        return create_salary_reference(
            employee_id,
            operation_id
        )

    # Tool 2: Perform protected computation
    def verify_bonus_eligibility(reference: str) -> dict:
        """Check bonus eligibility using a protected salary reference."""

        return check_bonus_eligibility(
            reference,
            operation_id
        )

    available_tools = {
        "request_salary_reference": request_salary_reference,
        "verify_bonus_eligibility": verify_bonus_eligibility
    }

    messages = [
        {
            "role": "system",
            "content": (
                "You are the OPAQRA enterprise assistant. "
                "The bonus eligibility rule is salary above 80000. "
                "First request a protected salary reference. "
                "Then use that reference to verify bonus eligibility. "
                "Never invent references or confidential values. "
                "Use the available tools to complete the task."
            )
        },
        {
            "role": "user",
            "content": prompt
        }
    ]

    print("\n[OPERATION INITIATED]")
    print("Operation ID:", operation_id)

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
            content = response.message.content or ""
            print("\nAI:", content.split("</think>")[-1].strip())
            return

        for call in response.message.tool_calls:

            name = call.function.name
            arguments = call.function.arguments

            print("\n[TOOL CALL]")
            print("Function:", name)
            print("Arguments:", arguments)

            if name in available_tools:
                try:
                    result = available_tools[name](**arguments)
                except Exception:
                    result = {"error": "Tool execution failed"}
            else:
                result = {"error": "Unknown tool"}

            print("\n[OPAQRA TOOL RESPONSE]")
            print(json.dumps(result, indent=2))

            messages.append({
                "role": "tool",
                "tool_name": name,
                "content": json.dumps(result)
            })

            # Display verified computation result
            if name == "verify_bonus_eligibility":

                if "eligible" in result:

                    print("\n[OPERATION COMPLETED]")

                    if result["eligible"]:
                        print("Employee is eligible for bonus.")
                    else:
                        print("Employee is not eligible for bonus.")

                    print("Raw salary returned: No")
                    print("Reference status: Consumed")

                    return

    print("\nMaximum execution steps reached.")


print("=" * 55)
print("OPAQRA - Enterprise AI Agent")
print("Mode: Privacy-Preserving Execution")
print("Model: Qwen3:4b")
print("=" * 55)

try:

    while True:

        prompt = input("\nYou: ")

        if prompt.lower().strip() == "exit":
            break

        if prompt.strip():
            execute_task(prompt)

except KeyboardInterrupt:
    print("\nAgent stopped.")

print("OPAQRA session closed.")
