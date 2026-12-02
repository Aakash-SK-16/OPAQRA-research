export const dynamic = 'force-dynamic';
export async function GET() {
  try {
    const r = await fetch('http://127.0.0.1:8200/api/recover', {cache:'no-store',signal:AbortSignal.timeout(20000)});
    if (!r.ok) throw new Error();
    return Response.json(await r.json(), {headers:{'Cache-Control':'no-store'}});
  } catch { return Response.json({error:'Monitoring unavailable'}, {status:503}); }
}
