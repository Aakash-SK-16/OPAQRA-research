export const dynamic = 'force-dynamic';
export async function GET() {
  try {
    const response = await fetch('http://127.0.0.1:8200/api/overview', {cache:'no-store',signal:AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error('Telemetry unavailable');
    const data = await response.json();
    return Response.json(data,{headers:{'Cache-Control':'no-store'}});
  } catch {return Response.json({detail:'Monitoring API unavailable'},{status:503});}
}
