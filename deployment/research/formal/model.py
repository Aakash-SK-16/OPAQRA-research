"""Finite transition models of selected OPAQRA protocol properties (not a code proof)."""
from dataclasses import dataclass, replace
from collections import deque

ABSENT, READY, PROCESSING, COMPLETED, UNCONFIRMED = range(5)

@dataclass(frozen=True)
class Workflow:
    stages: tuple = (ABSENT,)*3
    admissions: tuple = (0,)*3
    # Each recipient's durable handoff registration; one envelope per edge.
    handoffs: tuple = (False, False)
    # Agent knows reference only after successful predecessor response delivery.
    known: tuple = (False,)*3
    # Response is available to deliver (one-shot); loss is possible.
    pending: tuple = (False,)*3
    expired: bool = False
    outbox: int = 0
    receipt: bool = False
    # Receiver crash after replay commit and before stage issuance.
    interrupted: tuple = (False, False)


def setat(seq, i, value):
    return seq[:i] + (value,) + seq[i+1:]


def workflow_steps(s, mutation='none'):
    if not s.expired:
        yield 'expire authorization/references (abstract)', replace(s, expired=True)
        if s.stages[0] == ABSENT:
            yield 'HR start: issue reference', replace(s, stages=setat(s.stages,0,READY), pending=setat(s.pending,0,True))
    for i in range(3):
        if s.pending[i]:
            yield f'deliver reference {i}', replace(s, pending=setat(s.pending,i,False), known=setat(s.known,i,True))
            yield f'lose reference response {i}', replace(s, pending=setat(s.pending,i,False))
        if not s.expired and s.known[i] and (s.stages[i] == READY or (mutation=='reconsume' and s.stages[i]==COMPLETED and s.admissions[i]<2)):
            yield f'admit stage {i}', replace(s, stages=setat(s.stages,i,PROCESSING), admissions=setat(s.admissions,i,s.admissions[i]+1))
        if s.stages[i] == PROCESSING:
            yield f'processing failure at {i}', replace(s, stages=setat(s.stages,i,UNCONFIRMED))
            if i==2:
                yield 'notification atomic completion/outbox', replace(s, stages=setat(s.stages,i,COMPLETED), outbox=2)
            elif s.stages[i+1] == READY:
                yield f'complete sender {i}, response pending', replace(s, stages=setat(s.stages,i,COMPLETED), pending=setat(s.pending,i+1,True))
    for i in range(2):
        if s.stages[i] == PROCESSING and not s.expired and not s.handoffs[i]:
            yield f'recipient {i+1} commits replay record', replace(s, handoffs=setat(s.handoffs,i,True))
        if s.handoffs[i] and s.stages[i+1]==ABSENT and not s.interrupted[i]:
            yield f'receiver {i+1} interrupted before issue', replace(s, interrupted=setat(s.interrupted,i,True))
            if not s.expired:
                # Receiver may finish after sender's timeout/failure.
                yield f'recipient {i+1} commits stage issue', replace(s, stages=setat(s.stages,i+1,READY))
    if not s.expired and s.known[2] and (s.stages[2]==COMPLETED or mutation=='early_receipt') and not s.receipt:
        yield 'signed receipt', replace(s, receipt=True)


def workflow_invariants(s):
    return {
        'at_most_one_admission_per_stage': all(n<=1 for n in s.admissions),
        'admission_status_consistent': all((n==1)==(v in (PROCESSING,COMPLETED,UNCONFIRMED)) for n,v in zip(s.admissions,s.stages)),
        'successor_requires_predecessor_admission': all(s.stages[i+1]==ABSENT or s.admissions[i]==1 for i in range(2)),
        'successor_requires_handoff_registration': all(s.stages[i+1]==ABSENT or s.handoffs[i] for i in range(2)),
        'agent_reference_causal_delivery': all(not s.known[i+1] or s.stages[i]==COMPLETED for i in range(2)),
        'notification_outbox_atomic': (s.outbox==2)==(s.stages[2]==COMPLETED) and s.outbox in (0,2),
        'receipt_requires_completion': not s.receipt or s.stages[2]==COMPLETED,
    }

@dataclass(frozen=True)
class Quota:
    now: int = 0
    # Four distinct workflows for one fixed principal/resource/action scope.
    admitted_at: tuple = (-1,)*4
    violated: bool = False


def quota_steps(s, mutation='none'):
    if s.now<4:
        yield 'advance one abstract time unit', replace(s, now=s.now+1)
    # Window=2 abstract units; models strict > cutoff, not wall clock seconds.
    used=sum(t>=0 and t>s.now-2 for t in s.admitted_at)
    for i,t in enumerate(s.admitted_at):
        if t==-1 and (used<3 or mutation=='no_budget'):
            yield f'admit workflow {i}', replace(s, admitted_at=setat(s.admitted_at,i,s.now), violated=s.violated or used>=3)


def quota_invariants(s):
    return {'rolling_budget_never_exceeded': not s.violated and sum(t>=0 and t>s.now-2 for t in s.admitted_at)<=3}

@dataclass(frozen=True)
class Capability:
    count: int = 0
    expired: bool = False


def capability_steps(s, mutation='none'):
    if not s.expired:
        yield 'expire capability', replace(s,expired=True)
        if s.count==0 or (mutation=='reuse_capability' and s.count==1):
            yield 'admit valid capability', replace(s,count=s.count+1)


def capability_invariants(s):
    return {'at_most_one_capability_admission':s.count<=1}


def explore(initial, steps, invariants, mutation='none', witnesses=None):
    """BFS until reachable finite graph exhausted; shortest counterexample traces."""
    witnesses=witnesses or {}
    parents={initial:None}; queue=deque([initial]); edges=0; violations={}; found={}
    def trace(s):
        result=[]
        while parents[s] is not None:
            prev, action=parents[s]; result.append(action); s=prev
        return list(reversed(result))
    while queue:
        s=queue.popleft()
        for name,ok in invariants(s).items():
            if not ok and name not in violations: violations[name]=trace(s)
        for name,pred in witnesses.items():
            if name not in found and pred(s): found[name]=trace(s)
        for action,nxt in steps(s,mutation):
            edges+=1
            if nxt not in parents:
                parents[nxt]=(s,action); queue.append(nxt)
    return {'states':len(parents),'transitions':edges,'violations':violations,'witnesses':found}


def run_models():
    w=explore(Workflow(),workflow_steps,workflow_invariants,witnesses={
        'successful_workflow':lambda s:s.receipt,
        'handoff_replay_committed_but_stage_absent':lambda s:s.handoffs[0] and s.interrupted[0] and s.stages[0]==UNCONFIRMED and s.stages[1]==ABSENT,
        'successor_exists_but_reference_lost':lambda s:s.stages[0]==COMPLETED and s.stages[1]==READY and not s.pending[1] and not s.known[1],
    })
    q=explore(Quota(),quota_steps,quota_invariants,witnesses={'fourth_after_window':lambda s:all(t>=0 for t in s.admitted_at)})
    c=explore(Capability(),capability_steps,capability_invariants)
    mutants={name:explore(init,steps,inv,mutation=name) for name,init,steps,inv in [
        ('reconsume',Workflow(),workflow_steps,workflow_invariants),('early_receipt',Workflow(),workflow_steps,workflow_invariants),('no_budget',Quota(),quota_steps,quota_invariants),('reuse_capability',Capability(),capability_steps,capability_invariants)]}
    return {'workflow':w,'quota':q,'capability_prototype':c,'negative_controls':mutants}
