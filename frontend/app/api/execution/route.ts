export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';
const allowedOrigins = new Set(['http://127.0.0.1:3000', 'http://localhost:3000']);
const reply = (data: unknown, status: number) => Response.json(data, {status, headers:{'Cache-Control':'no-store'}});
async function forward(request: Request, method: 'GET'|'POST') {
  const origin = request.headers.get('origin');
  if ((method === 'POST' && (!origin || !allowedOrigins.has(origin))) || (origin && !allowedOrigins.has(origin))) return reply({detail:'Local origin required'},403);
  const token = request.headers.get('x-operator-token');
  if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) return reply({detail:'Operator token required'},401);
  try {
    const path = method === 'POST' ? 'execute' : 'history';
    const upstream = await fetch(`http://127.0.0.1:8300/api/${path}`, {method,headers:{'X-Operator-Token':token},cache:'no-store',redirect:'error',signal:AbortSignal.timeout(method==='POST'?250000:10000)});
    return reply(await upstream.json(),upstream.status);
  } catch {
    return reply({detail:method==='POST'?'Execution outcome unknown. Check history and resource ledgers before retrying.':'Execution API unavailable.'},503);
  }
}
export async function GET(request: Request) {return forward(request,'GET');}
export async function POST(request: Request) {return forward(request,'POST');}
