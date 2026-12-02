"""Research-only HTTP adapter; fixed role, workload and fixture per process."""
import argparse
import json
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request
from urllib.error import HTTPError
from cryptography.hazmat.primitives import serialization
from cryptography.exceptions import InvalidSignature
from opaqra_core.handoff import canonical, ResourceIdentity, HandoffEngine
from opaqra_core.proof import ResourceRequestVerifier
from opaqra_core.stage_bound import BoundedStageRegistry, BudgetExceeded
from deployment.research.atomic_handoff.receiver import AtomicReceiver
from deployment.research.multi_workload.run_workloads import ROLES, ACTIONS, PATHS, sha, require, query
from deployment.research.multi_workload.workloads import WORKLOADS, CASES

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def post(url, data, headers=None):
    body=canonical(data)
    req=Request(url,body,headers or {'Content-Type':'application/json'},method='POST')
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=10) as r:
            return r.status,json.loads(r.read(65537))
    except HTTPError as e:
        with e: return e.code,json.loads(e.read(65537))

class Service:
    def __init__(self, index, workload, case, facts, keys, state, peer):
        self.i=index; self.work=WORKLOADS[workload]; self.case=case; self.facts=facts; self.peer=peer
        require(case in CASES,'Case')
        self.role=ROLES[index]
        self.identity=object.__new__(ResourceIdentity); self.identity.resource_id=self.role
        private=lambda f:serialization.load_pem_private_key((keys/f).read_bytes(),password=None)
        public=lambda f:serialization.load_pem_public_key((keys/f).read_bytes())
        self.identity.signing_key=private('signing.pem'); self.identity.encryption_key=private('encryption.pem')
        self.admin=public('admin.pem'); self.agent=public('agent.pem')
        self.verify=ResourceRequestVerifier(self.agent,state/'nonces.db',self.role)
        db=state/'stages.db'
        if index:
            key=public('previous.pem')
            self.receiver=AtomicReceiver(db,self.identity,key) if db.exists() else AtomicReceiver.create(db,self.identity,key)
            self.reg=self.receiver.registry
        else: self.reg=BoundedStageRegistry(db,self.role)
        if index<2:
            self.engine=HandoffEngine(self.identity,state/'seal.db'); self.next_key=public('next.pem')
    def authorize(self,ticket):
        require(isinstance(ticket,dict) and set(ticket)=={'payload','signature'},'Ticket shape')
        c=ticket['payload']; self.admin.verify(bytes.fromhex(ticket['signature']),canonical(c))
        require(set(c)=={'protocol','workload','case','workflow_id','principal','agent_key_hash','issued_at','expires_at'},'Ticket claims')
        require(c['protocol']=='OPAQRA-RESEARCH-WORKLOAD-V1' and c['workload']==self.work.name and c['case']==self.case and c['principal']=='AGENT001' and c['agent_key_hash']==sha(self.agent.public_bytes_raw()),'Ticket scope')
        require(isinstance(c['workflow_id'],str) and len(c['workflow_id'])==32 and all(x in '0123456789abcdef' for x in c['workflow_id']),'Workflow ID')
        require(type(c['issued_at']) in (int,float) and type(c['expires_at']) in (int,float) and c['issued_at']<=time.time()<c['expires_at']<=c['issued_at']+300,'Ticket expiry')
        return c
    def dispatch(self,path,body,headers):
        inbox=path=='/internal/inbox' and self.i>0
        if not inbox:
            if path not in ((PATHS[0],PATHS[1]) if self.i==0 else (PATHS[self.i+1],)): return 404,{'error':'route'}
            if not self.verify.verify('POST',path,body,headers)[0]: return 401,{'error':'proof'}
        try:
            data=json.loads(body); require(set(data)==({'ticket','envelope'} if inbox else {'ticket'} if path==PATHS[0] else {'ticket','reference'}),'Body shape')
            c=self.authorize(data['ticket']); w=c['workflow_id']; t=sha(canonical(data['ticket'])); p=c['principal']; exp=c['expires_at']
            if inbox:
                ref=self.receiver.receive(data['envelope'],w,t,p,exp)
                return 200,{'reference':ref,'stage':('calculation','notification')[self.i-1]}
            if path==PATHS[0]: return 200,{'reference':self.reg.issue(w,t,p,{},exp),'stage':'eligibility'}
            payload=self.reg.consume(data['reference'],w,t,p)
        except BudgetExceeded: return 429,{'error':'budget'}
        except (ValueError,KeyError,TypeError,InvalidSignature,AttributeError): return 403,{'error':'authorization or state'}
        try:
            if self.i==0:
                a,b=self.work.eligibility_fields
                outgoing={'ids':[r[0] for r in query(self.facts,f'SELECT id FROM facts WHERE {a}=1 AND {b}=1 ORDER BY id')]}
            elif self.i==1:
                require(set(payload)=={'ids'},'Bad eligibility payload'); awards=[]
                for record in payload['ids']:
                    amount=self.work.calculate(query(self.facts,f'SELECT {self.work.amount_field} FROM facts WHERE id=?',(record,))[0][0])
                    if amount>0: awards.append({'id':record,'amount':amount})
                outgoing={'awards':awards}
            else:
                require(set(payload)=={'awards'},'Bad calculation payload'); items=[]
                for row in payload['awards']:
                    name,recipient=query(self.facts,'SELECT name,recipient FROM facts WHERE id=?',(row['id'],))[0]
                    items.append({'employee_id':row['id'],'recipient':recipient,'message':f'{name}: {self.work.message_label} {row["amount"]} minor units.'})
                self.reg.complete(w,items)
                return 200,{'status':'completed','notifications':'prepared'}
            envelope=self.engine.seal(ROLES[self.i+1],self.next_key,w,ACTIONS[self.i],outgoing)
            status,result=post(self.peer+'/internal/inbox',{'ticket':data['ticket'],'envelope':envelope})
            require(status==200 and set(result)=={'reference','stage'} and result['stage']==('calculation','notification')[self.i] and isinstance(result['reference'],str) and result['reference'].startswith('opq_stage_') and len(result['reference'])==53,'Successor response')
            self.reg.complete(w)
            return 200,result
        except Exception:
            self.reg.fail(w); return 502,{'error':'unconfirmed'}

def serve(service,host,port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send_json(self,status,data):
            raw=canonical(data); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
        def do_GET(self): self.send_json(200,{'role':service.role,'workload':service.work.name,'case':service.case}) if self.path=='/health' else self.send_json(404,{'error':'route'})
        def do_POST(self):
            try:
                self.connection.settimeout(15)
                n=int(self.headers.get('Content-Length','-1'))
                if self.headers.get('Transfer-Encoding') or not 0<=n<=65536 or len(self.headers.get_all('Content-Length',[]))!=1: return self.send_json(400,{'error':'length'})
                code,result=service.dispatch(self.path,self.rfile.read(n),self.headers)
            except Exception: code,result=500,{'error':'internal'}
            self.send_json(code,result)
    return ThreadingHTTPServer((host,port),Handler)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--index',type=int,choices=range(3),required=True); p.add_argument('--workload',required=True);p.add_argument('--case',required=True);p.add_argument('--facts',type=Path,required=True);p.add_argument('--keys',type=Path,required=True);p.add_argument('--state',type=Path,required=True);p.add_argument('--peer',default='');p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=0);a=p.parse_args()
    service=Service(a.index,a.workload,a.case,a.facts,a.keys,a.state,a.peer)
    with serve(service,a.host,a.port) as server:
        print(server.server_address[1],flush=True); server.serve_forever()
if __name__=='__main__':main()
