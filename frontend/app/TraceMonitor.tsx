'use client';
import {useEffect,useState} from 'react';
type Event = {event_id:string;resource:string;event_type:string;endpoint:string;http_status:number;latency_ms:number;recorded_at:number};
type Snapshot = {timestamp:string;complete_snapshot:boolean;available_registries:string[];summary:{total_events:number;successful_requests:number;rejected_requests:number;resource_errors:number};events:Event[];collection_time_ms:number};
const roles=['all','hr','payroll','notification'];
const filters=['All','Success','Rejected','Errors'];
export default function TraceMonitor({paused}:{paused:boolean}) {
 const [resource,setResource]=useState('all'),[filter,setFilter]=useState('All'),[data,setData]=useState<Snapshot|null>(null),[error,setError]=useState(false),[refresh,setRefresh]=useState(0),[busy,setBusy]=useState(false),[now,setNow]=useState(Date.now());
 useEffect(()=>{const t=setInterval(()=>setNow(Date.now()),1000);return()=>clearInterval(t)},[]);
 useEffect(()=>{setData(null);setError(false)},[resource]);
 useEffect(()=>{
  let disposed=false;let running=false;const controller=new AbortController();
  async function load(){if(running||disposed)return;running=true;setBusy(true);try{const r=await fetch('/api/trace?resource='+resource,{cache:'no-store',signal:controller.signal});if(!r.ok)throw new Error();const d:Snapshot=await r.json();if(!Array.isArray(d.events)||!d.summary)throw new Error();if(!disposed){setData(d);setError(false);setNow(Date.now())}}catch{if(!disposed)setError(true)}finally{running=false;if(!disposed)setBusy(false)}}
  void load();const timer=paused?null:setInterval(()=>void load(),5000);return()=>{disposed=true;controller.abort();if(timer)clearInterval(timer)};
 },[resource,paused,refresh]);
 const rows=(data?.events??[]).filter(e=>filter==='All'||(filter==='Success'&&e.http_status>=200&&e.http_status<300)||(filter==='Rejected'&&e.http_status>=400&&e.http_status<500)||(filter==='Errors'&&e.http_status>=500));
 const stale=!!data&&(now-Date.parse(data.timestamp)>20000);
 const summary=data?.summary;
 function download(){if(!data)return;const url=URL.createObjectURL(new Blob([JSON.stringify({timestamp:data.timestamp,resource,filter,complete_snapshot:data.complete_snapshot,events:rows},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='opaqra-trace.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
 return <section className="panel tracePanel"><div className="sectionHead"><div><h2>Resource event log</h2><p className="fine">Protected endpoints · newest 200 records</p></div><button className="iconButton" disabled={busy} onClick={()=>setRefresh(x=>x+1)}>Refresh</button></div>
 <div className="traceControls"><div className="traceGroup" aria-label="Resource filter">{roles.map(r=><button key={r} aria-pressed={resource===r} onClick={()=>setResource(r)}>{r==='all'?'All resources':r==='hr'?'HR':r[0].toUpperCase()+r.slice(1)}</button>)}</div><button className="export" disabled={!data} onClick={download}>Export events</button></div>
 <div className="traceStrip">{[['Events',summary?.total_events],['Success',summary?.successful_requests],['Rejected',summary?.rejected_requests],['Errors',summary?.resource_errors]].map(([label,value])=><div key={label}><small>{label}</small><strong>{value??'—'}</strong></div>)}</div>
 <div className="traceControls"><div className="traceGroup" aria-label="Response filter">{filters.map(f=><button key={f} aria-pressed={f===filter} onClick={()=>setFilter(f)}>{f}</button>)}</div><small>{error?'Disconnected':paused?'Paused':stale?'Stale':data?'Snapshot '+new Date(data.timestamp).toLocaleTimeString():'Connecting'}</small></div>
 {error&&<p className="warning" role="alert">Trace API unavailable. Verify port 8200 and /api/trace. Previous results may be stale.</p>}{data&&!data.complete_snapshot&&<p className="warning">Partial snapshot — counters cover accessible registries only.</p>}
 <div className="scrollTable traceTable"><table><thead><tr><th>Time</th><th>Resource</th><th>Decision</th><th>HTTP</th><th>Latency</th><th>Endpoint</th></tr></thead><tbody>{rows.map(e=><tr key={e.event_id}><td>{new Date(e.recorded_at*1000).toLocaleTimeString()}</td><td>{e.resource.replace('_SERVICE','')}</td><td>{e.event_type.replace(/_/g,' ').toLowerCase()}</td><td><span className={'traceCode '+(e.http_status>=500?'err':e.http_status>=400?'deny':'ok')}>{e.http_status}</span></td><td>{e.latency_ms.toFixed(2)} ms</td><td>{e.endpoint}</td></tr>)}{!rows.length&&<tr><td colSpan={6}>{data?'No matching recorded events.':'Awaiting Trace snapshot.'}</td></tr>}</tbody></table></div><p className="fine">{rows.length} displayed · totals cover all recorded events for the selected resource(s), not just this table. Request events are not unique workflows. Polling every 5 seconds.</p></section>
}
