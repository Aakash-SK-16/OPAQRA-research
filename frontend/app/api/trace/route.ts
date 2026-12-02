export const dynamic = 'force-dynamic';
export async function GET(request: Request) {
  const query = new URL(request.url).searchParams;
  const resource = query.get('resource') || 'all';
  if (!['all','hr','payroll','notification'].includes(resource)) return Response.json({error:'Invalid resource'}, {status:400});
  try {
    const r = await fetch(`http://127.0.0.1:8200/api/trace?resource=${resource}&limit=200`, {cache:'no-store',signal:AbortSignal.timeout(12000)});
    if (!r.ok) throw new Error();
    return Response.json(await r.json(), {headers:{'Cache-Control':'no-store'}});
  } catch { return Response.json({error:'Trace API unavailable'}, {status:503}); }
}
