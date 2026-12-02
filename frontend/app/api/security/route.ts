export const runtime='nodejs';
export const dynamic='force-dynamic';
const names=new Set(['entry','identity','references','handoff','bound','flow','isolation','all']);
const origins=new Set(['http://127.0.0.1:3000','http://localhost:3000']);
const reply=(data:unknown,status:number)=>Response.json(data,{status,headers:{'Cache-Control':'no-store'}});
async function forward(request:Request,method:'GET'|'POST'){
 const origin=request.headers.get('origin');
 if((method==='POST'&&!origin)||(origin&&!origins.has(origin)))return reply({detail:'Local origin required'},403);
 const token=request.headers.get('x-operator-token');
 if(!token||!/^[A-Za-z0-9_-]{43}$/.test(token))return reply({detail:'Operator token required'},401);
 const test=new URL(request.url).searchParams.get('test')||'';
 if(method==='POST'&&!names.has(test))return reply({detail:'Unknown test'},404);
 try{
 const r=await fetch('http://127.0.0.1:8400/api/'+(method==='GET'?'history':'tests/'+test),{method,headers:{'X-Operator-Token':token},cache:'no-store',redirect:'error',signal:AbortSignal.timeout(method==='GET'?10000:240000)});
 return reply(await r.json(),r.status);
 }catch{return reply({detail:'Security Lab unavailable or result unconfirmed. Load history before retrying.'},503);}
}
export async function GET(r:Request){return forward(r,'GET')}
export async function POST(r:Request){return forward(r,'POST')}
