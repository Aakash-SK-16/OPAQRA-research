"""Disposable recipient-only comparison, never opens deployment databases."""
import argparse, hashlib, json, os, random, sqlite3, statistics, sys, tempfile, time, uuid, platform
from contextlib import closing
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from opaqra_core.handoff import HandoffEngine, ResourceIdentity, canonical
from opaqra_core.proof import ResourceRequestSigner
from deployment.research.atomic_handoff.receiver import AtomicReceiver
from deployment.research.reference_delivery.recovery import ReferenceRecovery, PROTOCOL, digest
from deployment.research.recovery_comparison.durable import DurableRetrieval
HERE=Path(__file__).resolve().parent
CASES=('no_fault','lost_response','lost_recovery_response','old_reference_known')
PAYLOAD={'employees':['SYNTH001','SYNTH003']}

def require(ok,msg):
    if not ok: raise ValueError(msg)

def verify_sources():
    expected=json.loads((HERE/'source_manifest.json').read_text())
    for name,sha in expected.items():
        require(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==sha,'Source mismatch: '+name)
    return expected

def signed(key,payload):
    return {'payload':payload,'signature':key.sign(canonical(payload)).hex()}

def timed(fn):
    t=time.perf_counter_ns(); v=fn(); return v,(time.perf_counter_ns()-t)/1e6

class Lab:
    def __init__(self, root, variant):
        self.root=root; self.variant=variant
        self.hr=ResourceIdentity('HR_SERVICE'); self.pay=ResourceIdentity('PAYROLL_SERVICE')
        self.admin=Ed25519PrivateKey.generate(); self.agent=Ed25519PrivateKey.generate()
        self.receiver=AtomicReceiver.create(root/'stage.db',self.pay,self.hr.signing_public_key())
        if variant=='retrieval':
            # Trusted key is kept separately from the SQLite reference envelope.
            key=AESGCM.generate_key(bit_length=256)
            fd=os.open(root/'retention.key',os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,'wb') as f: f.write(key)
            self.receiver.retention_key=key
            with closing(self.receiver._connect()) as c,c:
                c.execute('CREATE TABLE retained_reference (workflow_id TEXT PRIMARY KEY REFERENCES stages(workflow_id), nonce BLOB NOT NULL, ciphertext BLOB NOT NULL)')
            issue=self.receiver.registry._issue_in_transaction
            def retained(c,w,th,p,payload,expiry):
                ref=issue(c,w,th,p,payload,expiry)
                nonce=os.urandom(12); aad=canonical([self.pay.resource_id,w,th,p,digest(ref.encode())])
                c.execute('INSERT INTO retained_reference VALUES (?,?,?)',(w,nonce,AESGCM(key).encrypt(nonce,ref.encode(),aad)))
                return ref
            self.receiver.registry._issue_in_transaction=retained
        self.reopen_recovery()
        now=time.time(); self.w='synthetic-workflow'
        self.ticket=signed(self.admin,{'protocol':'OPAQRA-STAGED-V1','principal':'AGENT001','department':'Engineering','operation':'prepare_bonus_notifications','bonus_percent':10,'agent_key_fingerprint':self.recovery.fingerprint,'workflow_id':self.w,'issued_at':now,'expires_at':now+300})
        self.th=digest(canonical(self.ticket))
        self.env=HandoffEngine(self.hr,root/'hr.db').seal(self.pay.resource_id,self.pay.encryption_public_key(),self.w,'calculate_bonus',PAYLOAD)
    def reopen_recovery(self):
        cls=DurableRetrieval if self.variant=='retrieval' else ReferenceRecovery
        self.recovery=cls(self.receiver,self.admin.public_key(),self.agent.public_key(),self.root/'nonces.db')
    def reopen(self):
        self.receiver=AtomicReceiver(self.root/'stage.db',self.pay,self.hr.signing_public_key())
        if self.variant=='retrieval': self.receiver.retention_key=(self.root/'retention.key').read_bytes()
        self.reopen_recovery()
    def issue(self): return self.receiver.receive(self.env,self.w,self.th,'AGENT001',self.ticket['payload']['expires_at'])
    def row(self):
        with closing(self.receiver._connect()) as c: return c.execute('SELECT * FROM stages WHERE workflow_id=?',(self.w,)).fetchone()
    def counts(self):
        with closing(self.receiver._connect()) as c: return [c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('atomic_handoffs','stages','bound_admissions','outbox')]
    def grant(self,**changes):
        now=time.time(); p={'protocol':PROTOCOL,'workflow_id':self.w,'ticket_hash':self.th,'principal':'AGENT001','resource':self.pay.resource_id,'predecessor':'HR_SERVICE','predecessor_status':'COMPLETED','reference_hash':self.row()[1],'issued_at':now,'expires_at':now+60};p.update(changes);return signed(self.admin,p)
    def request(self,grant,key=None):
        body=canonical({'ticket':self.ticket,'grant':grant});return body,ResourceRequestSigner(key or self.agent,self.pay.resource_id).sign('POST',self.recovery.path,body)
    def recover(self,grant=None): return self.recovery.recover(*self.request(grant or self.grant()))
    def consume(self,ref): return self.receiver.registry.consume(ref,self.w,self.th,'AGENT001')
    def retention_bytes(self):
        if self.variant=='rotation': return 0
        with closing(self.receiver._connect()) as c: return c.execute('SELECT length(nonce)+length(ciphertext) FROM retained_reference').fetchone()[0]

def denied(fn):
    try: fn()
    except ValueError: return True
    return False

def trial(variant,case):
    with tempfile.TemporaryDirectory(prefix='opaqra-comparison-') as tmp:
        lab=Lab(Path(tmp),variant); old,issue_ms=timed(lab.issue); before=lab.row(); ref=old
        recovery_ms=[]; grant_ms=[]; retained=lab.retention_bytes(); old_accepted=None
        require(denied(lab.issue),'Duplicate handoff accepted')
        if case!='no_fault':
            # Discard delivery in harness; reopen durable state, not a real process kill.
            lab.reopen()
            for attempt in range(2 if case=='lost_recovery_response' else 1):
                grant,t=timed(lab.grant);grant_ms.append(t)
                ref,t=timed(lambda:lab.recover(grant));recovery_ms.append(t)
                require(lab.row()[:1]+lab.row()[2:]==before[:1]+before[2:],'Recovery changed stage scope/state')
                require(lab.counts()==[1,1,0,0],'Recovery changed admissions')
                if case=='lost_recovery_response' and attempt==0:lab.reopen()
            require((ref!=old)==(variant=='rotation'),'Wrong reference semantics')
        if case=='old_reference_known':
            try: payload=lab.consume(old);old_accepted=True
            except ValueError: old_accepted=False;payload=lab.consume(ref)
            require(old_accepted==(variant=='retrieval'),'Unexpected old-reference outcome')
        else: payload=lab.consume(ref)
        require(payload==PAYLOAD,'Protected payload mismatch')
        require(denied(lambda:lab.consume(ref)),'Duplicate business admission')
        require(denied(lab.recover),'Recovery after admission accepted')
        lab.receiver.registry.complete(lab.w)
        require(lab.row()[4]=='{}' and lab.row()[6]=='COMPLETED','Completion did not clear payload')
        require(lab.counts()==[1,1,1,0],'Unexpected durable counts')
        return {'variant':variant,'case':case,'exact_payload':True,'issue_ms':issue_ms,'grant_ms':grant_ms,'recovery_ms':recovery_ms,'retained_envelope_bytes':retained,'old_reference_accepted':old_accepted,'admissions':1,'outbox':0}

def execute(pairs,seed):
    sources=verify_sources();rng=random.Random(seed);rows=[]
    for case in CASES:
        for pair in range(pairs):
            variants=['rotation','retrieval'];rng.shuffle(variants)
            for v in variants: rows.append({'pair':pair,**trial(v,case)})
        print(case,':',pairs*2,'recipient trials passed',flush=True)
    summary={}
    for case in CASES:
        summary[case]={}
        for v in ('retrieval','rotation'):
            a=[r for r in rows if r['case']==case and r['variant']==v]; rec=[sum(r['recovery_ms']) for r in a if r['recovery_ms']]
            summary[case][v]={'n':len(a),'exact':sum(r['exact_payload'] for r in a),'issue_median_ms':statistics.median(r['issue_ms'] for r in a),'recovery_sum_median_ms':statistics.median(rec) if rec else None,'grant_sum_median_ms':statistics.median(sum(r['grant_ms']) for r in a) if rec else None,'old_reference_accepted':sum(r['old_reference_accepted'] is True for r in a) if case=='old_reference_known' else None,'retained_envelope_bytes':sorted(set(r['retained_envelope_bytes'] for r in a))}
        if case!='no_fault':
            by={(r['pair'],r['variant']):sum(r['recovery_ms']) for r in rows if r['case']==case}
            ds=[by[i,'rotation']-by[i,'retrieval'] for i in range(pairs)]
            summary[case]['paired_rotation_minus_retrieval_ms']={'median':statistics.median(ds),'min':min(ds),'max':max(ds)}
    return {'revision':'29.6.1-recipient-component','finished':True,'scope':'Synthetic recipient-only component comparison; trusted predecessor attestation; no HTTP, Docker, real process kill, full workflow or independent reproduction.','pairs_per_case':pairs,'seed':seed,'source_hashes':sources,'experiment_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in HERE.glob('*.py')},'python':platform.python_version(),'platform':platform.platform(),'sqlite':sqlite3.sqlite_version,'summary':summary,'trials':rows}

def main():
    p=argparse.ArgumentParser();p.add_argument('--check',action='store_true');p.add_argument('--pairs',type=int,default=30);p.add_argument('--seed',type=int,default=296101);a=p.parse_args()
    require(1<=a.pairs<=100,'Pairs must be 1..100');verify_sources()
    if a.check: print('SOURCE PREFLIGHT PASSED: 6 pinned files');return
    result=execute(a.pairs,a.seed);folder=Path.home()/'.opaqra-research'/'recovery-comparison';folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    dest=folder/(uuid.uuid4().hex+'.json');fd=os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as f:json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps(result['summary'],indent=2));print('Report:',dest);print('COMPARISON PASSED:',len(result['trials']),'recipient trials')
if __name__=='__main__':main()
