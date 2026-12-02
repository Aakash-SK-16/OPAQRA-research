
import ollama
import json

from tools import get_employee, get_department_employees

available_tools = {
    "get_employee": get_employee,
    "get_department_employees": get_department_employees
}

print("=" * 45)
print("OPAQRA - Enterprise AI Agent")
print("Mode: Conventional execution")
print("=" * 45)

try:
    while True:

        prompt = input("\nYou: ")

        if prompt.lower() == "exit":
            break

        messages = [
            {
                "role": "system",
                "content": (
                    "You are an enterprise assistant. "
                    "Use the available tools to retrieve "
                    "employee information. "
                    "Never invent employee records."
                )
            },
            {
                "role": "user",
                "content": prompt
            }
        ]

        for step in range(5):

            response = ollama.chat(
                model="qwen3:4b",
                messages=messages,
                tools=list(available_tools.values()),
                think=False
            )

            messages.append(response.message)

            if not response.message.tool_calls:
                print("\nAI:", response.message.content)
                break

            for call in response.message.tool_calls:

                name = call.function.name
                arguments = call.function.arguments

                print("\n[TOOL CALL]")
                print("Function:", name)
                print("Arguments:", arguments)

                if name in available_tools:
                    try:
                        result = available_tools[name](
                            **arguments
                        )
                    except Exception as error:
                        result = {"error": str(error)}
                else:
                    result = {"error": "Unknown tool"}

                print("\n[DATA RECEIVED BY AI]")
                print(json.dumps(result, indent=2))

                messages.append({
                    "role": "tool",
                    "tool_name": name,
                    "content": json.dumps(result)
                })

        else:
            print("Maximum tool-call steps reached.")

except KeyboardInterrupt:
    print("\nAgent stopped.")

print("OPAQRA session closed.")
