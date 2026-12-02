'use client';
import {useRef,useState} from 'react';
type Metrics={inference_ms:number|null;resource_ms:number|null;total_ms:number|null};
type Entry=Metrics & {status:string;started_at:number;finished_at:number|null};
const duration=(n:number|null|undefined)=>n==null?'—':`${(n/1000).toFixed(3)} s`;
export default function ExecutionConsole({onCompleted}:{onCompleted:()=>void|Promise<void>}) {
 const secret=useRef<HTMLInputElement>(null), lock=useRef(false);
 const [approved,setApproved]=useState(false),[busy,setBusy]=useState(''),[error,setError]=useState(''),[result,setResult]=useState<Metrics|null>(null),[history,setHistory]=useState<Entry[]|null>(null);
 async function action(method:'GET'|'POST') {
  if(lock.current)return;
  const token=secret.current?.value.trim();
  if(!token){setError('Enter your local operator token.');return;}
  if(method==='POST'&&!approved)return;
  lock.current=true;setBusy(method);setError('');
  if(method==='POST'){setResult(null);setApproved(false);}
  try {
   const response=await fetch('/api/execution',{method,headers:{'X-Operator-Token':token},cache:'no-store'});
   const data=await response.json();
   if(!response.ok)throw new Error(data.detail||'Request rejected');
   if(method==='POST'){
    if(data.status!=='completed'||data.reference_status!=='consumed'||data.notifications!=='prepared'||!data.metrics)throw new Error('Completion not verified. Check resource ledgers.');
    setResult(data.metrics);void onCompleted();
   }else setHistory(data.executions);
  }catch(e){setError(e instanceof Error?e.message:'Request failed. Check execution history before retrying.');}
  finally{if(secret.current)secret.current.value='';lock.current=false;setBusy('');}
 }
 return <>
  <section className="panel topology execPanel"><div className="sectionHead"><div><div className="eyebrow">04 · PROTECTED EXECUTION</div><h2>Approved operations.</h2></div><span className="tag">Qwen3:4b · Local</span></div>
   <div className="execGrid"><div className="execScope"><h3>Engineering bonus workflow</h3><p>Identify eligible Engineering employees, calculate their fixed 10% bonuses and prepare their notifications.</p><p className="fine">Requires a fresh administrator-signed ticket. Notifications are prepared, not delivered.</p></div><div className="execAuth"><label htmlFor="operator-token">Operator token</label><input id="operator-token" ref={secret} type="password" autoComplete="off" spellCheck={false} disabled={!!busy} placeholder="Enter local operator token"/><small>Cleared after every request. Never stored by this page.</small><label className="execCheck"><input type="checkbox" checked={approved} disabled={!!busy} onChange={e=>setApproved(e.target.checked)}/> I approve this synthetic test workflow.</label><div className="execButtons"><button className="export" disabled={!!busy||!approved} onClick={()=>void action('POST')}>Execute workflow</button><button className="iconButton" disabled={!!busy} onClick={()=>void action('GET')}>Load history</button></div></div></div>
   {busy&&<div className="execNotice" role="status"><span className="execSpinner"/>{busy==='POST'?'Execution request in progress. Waiting for verified backend result.':'Loading recorded history.'}</div>}
   {error&&<div className="warning" role="alert">{error}</div>}
   {result&&<div className="execNotice" role="status">Verified completion · Notifications prepared · Reference consumed</div>}
  </section>
  <section className="panel"><div className="sectionHead"><div><div className="eyebrow">MEASURED PERFORMANCE</div><h2>Execution results.</h2></div></div><div className="execMetrics">{[{label:'AI inference',value:result?.inference_ms},{label:'Protected API',value:result?.resource_ms},{label:'End-to-end',value:result?.total_ms}].map(m=><div key={m.label}><small>{m.label}</small><strong>{duration(m.value)}</strong></div>)}</div><p className="fine">Latest verified execution from this browser session. No simulated stage progress.</p></section>
  <section className="panel"><div className="sectionHead"><div><div className="eyebrow">PERSISTENT EXECUTION HISTORY</div><h2>A record of execution.</h2></div></div><div className="scrollTable"><table><thead><tr><th>Started</th><th>Status</th><th>AI inference</th><th>Protected API</th><th>Total</th></tr></thead><tbody>{history?.map((r,i)=><tr key={`${r.started_at}-${i}`}><td>{new Date(r.started_at*1000).toLocaleString()}</td><td>{r.status}</td><td>{duration(r.inference_ms)}</td><td>{duration(r.resource_ms)}</td><td>{duration(r.total_ms)}</td></tr>)}{!history?.length&&<tr><td colSpan={5}>{history?'No recorded executions.':'Enter operator token and select Load history.'}</td></tr>}</tbody></table></div><p className="fine">History is read from the execution API, not the telemetry sample list. An unconfirmed outcome must be checked before retrying.</p></section>
 </>;
}
