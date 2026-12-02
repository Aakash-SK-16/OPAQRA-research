'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
type Role = 'hr'|'payroll'|'notification';
type Recover = {timestamp:string;complete_snapshot:boolean;summary:Record<string,number>|null;workflow_count:number|null;unreadable_registries:string[];warning:string};
type Ledger = {timestamp:string;checkpoint:string;fingerprint:string;status:string;resources:Record<Role,{sealed:number;current:number;unsealed:number}>|null;message:string};
const roles:Role[]=['hr','payroll','notification'];
const states=[['COMPLETED','Do not repeat completed operations.'],['WAITING','Use only the original authorized reference.'],['EXPIRED','Requires controlled administrator review.'],['UNCERTAIN','Inspect handoff evidence. Do not retry automatically.'],['INCONSISTENT','Quiesce writers and investigate persistent discrepancies.']];
function useSnapshot<T>(path:string){
 const [data,setData]=useState<T|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(false);
 const pending=useRef<AbortController|null>(null);
 const refresh=useCallback(async()=>{pending.current?.abort();const c=new AbortController();pending.current=c;setBusy(true);setError(false);setData(null);try{const r=await fetch(path,{cache:'no-store',signal:c.signal});if(!r.ok)throw new Error();const d=await r.json();if(!c.signal.aborted)setData(d)}catch{if(!c.signal.aborted)setError(true)}finally{if(!c.signal.aborted)setBusy(false)}},[path]);
 useEffect(()=>{void refresh();return()=>pending.current?.abort()},[refresh]);
 return {data,busy,error,refresh};
}
const clock=(s:string)=>new Date(s).toLocaleString();
export function RecoverView(){
 const {data,busy,error,refresh}=useSnapshot<Recover>('/api/recover');
 const s=data?.complete_snapshot?data.summary:null;
 return <div className="rlWorkspace"><section className="panel rlPanel"><div className="rlHead"><div><div className="rlEyebrow">RECOVER · CROSS-RESOURCE RECONCILIATION</div><h2>Workflow continuity</h2></div><button className="rlButton" disabled={busy} onClick={()=>void refresh()}>{busy?'Reconciling…':'Reconcile now'}</button></div>
 {error&&<p role="alert" className="rlWarning">Monitoring unavailable. No state verified.</p>}
 {data&&<p className="rlMeta">Observed {clock(data.timestamp)} · {data.complete_snapshot?'All registries readable':'Incomplete snapshot'}</p>}
 <div className="rlNumbers"><div><small>Workflows observed</small><strong>{data?.complete_snapshot?data.workflow_count??'—':'—'}</strong></div><div><small>Completed</small><strong>{s?s.COMPLETED??0:'—'}</strong></div><div><small>Needs review</small><strong>{s?(s.EXPIRED??0)+(s.UNCERTAIN??0)+(s.INCONSISTENT??0):'—'}</strong></div></div>
 <div className="rlRows">{states.map(([name,desc])=><div className="rlRow" key={name}><span className={'rlDot '+(name==='COMPLETED'?'rlGood':'')}/><div><b>{name}</b><small>{desc}</small></div><strong>{s?s[name]??0:'—'}</strong></div>)}</div>
 {data&&<p className="rlWarning">{data.warning}{data.unreadable_registries?.length?' Unreadable: '+data.unreadable_registries.join(', '):''}</p>}
 <p className="rlMeta">Manual observation only. No references, workflow identifiers, payloads or recovery credentials are exposed.</p></section></div>;
}
export function LedgerView(){
 const {data,busy,error,refresh}=useSnapshot<Ledger>('/api/ledger');
 const valid=data?.status==='VERIFIED_PREFIX';const r=valid?data.resources:null;
 const sum=(k:'sealed'|'current'|'unsealed')=>r?roles.reduce((a,role)=>a+r[role][k],0):'—';
 return <div className="rlWorkspace"><section className="panel rlPanel"><div className="rlHead"><div><div className="rlEyebrow">LEDGER · AUTHENTICATED AUDIT PREFIX</div><h2>Checkpoint integrity</h2></div><button className="rlButton" disabled={busy} onClick={()=>void refresh()}>{busy?'Verifying…':'Verify checkpoint'}</button></div>
 {error&&<p role="alert" className="rlWarning">Monitoring unavailable. No integrity claim can be made.</p>}
 <div className={'rlStatus '+(valid?'rlVerified':'')}>{data?.status??(busy?'VERIFYING':'NOT VERIFIED')}</div>
 {data&&<p className="rlMeta">{data.checkpoint} · Checked {clock(data.timestamp)}</p>}
 <div className="rlNumbers"><div><small>Sealed events</small><strong>{sum('sealed')}</strong></div><div><small>Current events</small><strong>{sum('current')}</strong></div><div><small>Unsealed events</small><strong>{sum('unsealed')}</strong></div></div>
 <div className="rlTable"><table><thead><tr><th>Resource</th><th>Sealed</th><th>Current</th><th>Unsealed</th></tr></thead><tbody>{roles.map(role=><tr key={role}><td>{role.toUpperCase()}</td><td>{r?.[role].sealed??'—'}</td><td>{r?.[role].current??'—'}</td><td>{r?.[role].unsealed??'—'}</td></tr>)}</tbody></table></div>
 {data&&<><p className={valid?'rlMeta':'rlWarning'}>{data.message}</p><div className="rlFingerprint"><small>Pinned audit identity · SHA-256</small><code>{data.fingerprint}</code></div></>}
 <p className="rlMeta">Verification covers the selected trusted prefix only; it does not prove completeness of unsealed events or verify business records. Signing remains in the terminal.</p></section></div>;
}
