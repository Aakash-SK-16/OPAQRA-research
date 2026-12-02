
import json
import time
from pathlib import Path

from sdk.secure_client import SecureOpaqraClient


print("=" * 55)
print("OPAQRA - DOCKER EXECUTION BENCHMARK")
print("=" * 55)

capabilities = json.loads(
    Path("/app/.opaqra_lab/capabilities.json").read_text()
)

client = SecureOpaqraClient(capabilities[0])

print("\n[RESOURCE CONNECTION]")
print(client.health())

print("\n[ISOLATION CHECK]")

database_exists = Path(
    "/app/datasets/enterprise.db"
).exists()

print("Database accessible:", database_exists)

assert database_exists is False

total_start = time.perf_counter()

print("\n[REFERENCE GENERATION]")

start = time.perf_counter()

reference_result = client.generate_reference("EMP001")

reference_time = (
    time.perf_counter() - start
) * 1000

assert "reference" in reference_result, reference_result

reference = reference_result["reference"]

print("Reference:", reference[:16] + "...")
print("Time:", round(reference_time, 3), "ms")

print("\n[PROTECTED COMPUTATION]")

start = time.perf_counter()

result = client.execute(reference)

execution_time = (
    time.perf_counter() - start
) * 1000

assert result.get("eligible") is True, result
assert "salary" not in result

print(json.dumps(result, indent=2))

print("Time:", round(execution_time, 3), "ms")

total_time = (
    time.perf_counter() - total_start
) * 1000

print("\n[REPLAY TEST]")

replay = client.execute(reference)

print(replay)

assert replay.get("status_code") == 403

print("\n" + "=" * 55)
print("BENCHMARK RESULTS")
print("=" * 55)

print("Reference generation:", round(reference_time, 3), "ms")
print("Protected computation:", round(execution_time, 3), "ms")
print("Total execution:", round(total_time, 3), "ms")
print("Raw salary returned: No")
print("Replay rejected: Yes")
print("Database mounted in agent: No")

print("\nALL DOCKER BENCHMARK CHECKS PASSED")
