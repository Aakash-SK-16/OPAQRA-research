
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const response = await fetch(
      "http://127.0.0.1:8200/api/bound",
      {
        cache: "no-store",
        signal: AbortSignal.timeout(15000)
      }
    );

    if (!response.ok) {
      throw new Error("Bound telemetry unavailable");
    }

    return Response.json(
      await response.json(),
      {
        headers: {
          "Cache-Control": "no-store"
        }
      }
    );

  } catch {
    return Response.json(
      { error: "Bound telemetry unavailable" },
      { status: 503 }
    );
  }
}
