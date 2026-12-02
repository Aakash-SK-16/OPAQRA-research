
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const response = await fetch(
      "http://127.0.0.1:8200/api/stages",
      {
        cache: "no-store",
        signal: AbortSignal.timeout(15000)
      }
    );

    if (!response.ok) {
      throw new Error("Stage monitoring unavailable");
    }

    const data = await response.json();

    return Response.json(data, {
      headers: {
        "Cache-Control": "no-store"
      }
    });
  } catch {
    return Response.json(
      {
        error: "Stage monitoring unavailable"
      },
      {
        status: 503
      }
    );
  }
}
