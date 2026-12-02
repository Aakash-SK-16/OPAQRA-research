"""Finite abstraction of the 28.6.4 HR->Payroll recovery lab, not code equivalence."""
from dataclasses import dataclass, replace
from collections import deque

ABSENT, READY, PROCESSING, COMPLETED, UNCONFIRMED = range(5)
MAX_ROTATIONS = 2
# HR and Notification each have one reference; Payroll has generations 0..2.

def at(xs, i, v):
    return xs[:i] + (v,) + xs[i+1:]

@dataclass(frozen=True)
class State:
    stages: tuple = (ABSENT,)*3
    admissions: tuple = (0,)*3
    handoffs: tuple = (False, False)
    # pending and known references: bit 0 HR, bits 1..3 Payroll, bit 4 Notification
    pending: int = 0
    known: int = 0
    lost: int = 0
    generation: int = 0
    grant: int = -1
    stopped: bool = False
    expired: bool = False
    outbox: int = 0
    receipt: bool = False
    reconciled: bool = False
    reconciled_uncertain: bool = False


def bit(s, i):
    return 1 << (0 if i == 0 else (1+s.generation if i == 1 else 4))


def eligible(s):
    return (not s.expired and s.stages[0] in (PROCESSING, UNCONFIRMED, COMPLETED)
            and s.admissions[0] == 1 and s.stages[1] == READY
            and s.admissions[1] == 0 and s.handoffs[0] and s.stages[2] == ABSENT)


def steps(s, mutation='none'):
    if not s.expired:
        yield 'expire ticket or stage (abstract)', replace(s, expired=True)
    if s.grant >= 0:
        yield 'expire recovery grant', replace(s, grant=-1)
    if s.stopped:
        yield 'restart services', replace(s, stopped=False)
    else:
        yield 'stop all service writers', replace(s, stopped=True)
    # Trusted host coordinator, only HR -> Payroll.
    if eligible(s) and (s.stopped or mutation == 'live_reconcile'):
        yield 'reconcile HR and sign current-generation grant', replace(s,
            stages=at(s.stages,0,COMPLETED), grant=s.generation, reconciled=True,
            reconciled_uncertain=s.reconciled_uncertain or s.stages[0]==UNCONFIRMED)
    if s.stopped:
        return
    if not s.expired and s.stages[0] == ABSENT:
        yield 'issue HR reference', replace(s,stages=at(s.stages,0,READY),pending=s.pending|1)
    for k in range(5):
        b=1<<k
        if s.pending & b:
            yield f'deliver response generation bit {k}', replace(s,pending=s.pending&~b,known=s.known|b)
            yield f'lose response generation bit {k}', replace(s,pending=s.pending&~b,lost=s.lost|b)
    for i, status in enumerate(s.stages):
        current=bit(s,i)
        available=s.known & current
        if mutation=='stale_reference' and i==1:
            available=s.known & 0b01110
        if not s.expired and status==READY and available:
            yield f'admit stage {i}', replace(s, stages=at(s.stages,i,PROCESSING),admissions=at(s.admissions,i,s.admissions[i]+1))
        if status!=PROCESSING:
            continue
        yield f'sender {i} becomes uncertain', replace(s,stages=at(s.stages,i,UNCONFIRMED))
        if i==2:
            yield 'atomic notification completion and outbox', replace(s,stages=at(s.stages,2,COMPLETED),outbox=2)
        elif s.handoffs[i] and s.stages[i+1]==READY:
            yield f'complete sender {i} and queue successor response', replace(s,stages=at(s.stages,i,COMPLETED),pending=s.pending|bit(s,i+1))
    for i in range(2):
        if not s.expired and s.stages[i]==PROCESSING and not s.handoffs[i] and s.stages[i+1]==ABSENT:
            # Interruption before commit leaves no durable mutation. Sender can fail separately.
            yield f'receiver {i+1} aborts before commit', s
            yield f'atomically register handoff and issue stage {i+1}', replace(s,handoffs=at(s.handoffs,i,True),stages=at(s.stages,i+1,READY))
            if mutation=='split_commit':
                yield f'commit replay record alone {i+1}',replace(s,handoffs=at(s.handoffs,i,True))
    # A valid signed grant for this workflow/resource and fresh V2 proof are assumed.
    if (s.generation < MAX_ROTATIONS and s.handoffs[0] and s.grant>=0
        and (s.grant==s.generation or mutation=='stale_grant')
        and (not s.expired or mutation=='expired_rotation')
        and ((s.stages[1]==READY and s.admissions[1]==0) or mutation=='admitted_rotation')):
        # Abort before commit preserves the reference hash.
        yield 'rotation aborts before commit',s
        yield 'commit reference rotation', replace(s,generation=s.generation+1,
            pending=s.pending | (1<<(s.generation+2)))
    if not s.expired and s.known & bit(s,2) and s.stages[2]==COMPLETED and not s.receipt:
        yield 'signed completion receipt',replace(s,receipt=True)


def state_invariants(s):
    return {
        'atomic_handoff_issuance': all(s.handoffs[i]==(s.stages[i+1]!=ABSENT) for i in range(2)),
        'at_most_one_admission': all(n<=1 for n in s.admissions),
        'admission_status_consistent': all((n==1)==(v in (PROCESSING,COMPLETED,UNCONFIRMED)) for n,v in zip(s.admissions,s.stages)),
        'successor_requires_sender_admission': all(s.stages[i+1]==ABSENT or s.admissions[i]==1 for i in range(2)),
        'causal_reference_delivery': (not (s.known & 0b01110) or s.stages[0]==COMPLETED) and (not (s.known & 16) or s.stages[1]==COMPLETED),
        'notification_outbox_atomic': s.outbox in (0,2) and (s.outbox==2)==(s.stages[2]==COMPLETED),
        'receipt_requires_completion': not s.receipt or s.stages[2]==COMPLETED,
        'reconciliation_preserves_single_admission': not s.reconciled or (s.stages[0]==COMPLETED and s.admissions[0]==1),
    }


def edge_invariants(s,action,t):
    rotate=action=='commit reference rotation'
    reconcile=action=='reconcile HR and sign current-generation grant'
    admit=action.startswith('admit stage ')
    i=int(action[-1]) if admit else 0
    return {
        'rotation_requires_current_grant': not rotate or s.grant==s.generation,
        'rotation_requires_live_unadmitted_stage': not rotate or (not s.expired and s.stages[1]==READY and s.admissions[1]==0 and s.stages[0]==COMPLETED and s.handoffs[0]),
        'rotation_preserves_business_state': not rotate or (s.stages,s.admissions,s.handoffs,s.outbox,s.expired)==(t.stages,t.admissions,t.handoffs,t.outbox,t.expired),
        'reconciliation_requires_quiescence': not reconcile or s.stopped,
        'reconciliation_requires_evidence': not reconcile or (eligible(s) and s.admissions==t.admissions and s.handoffs==t.handoffs),
        'admission_requires_current_reference': not admit or bool(s.known & bit(s,i)),
    }

WITNESSES={
    'recovered_workflow_receipt':lambda s:s.reconciled_uncertain and s.generation>=1 and s.receipt,
    'twice_rotated_after_lost_rotation_receipt':lambda s:s.reconciled_uncertain and s.generation==2 and bool(s.lost & 4) and s.receipt,
    'lost_rotation_response':lambda s:s.generation>=1 and s.stages[1]==READY and not (s.pending & bit(s,1)) and not (s.known & bit(s,1)),
    'sender_uncertain_without_successor':lambda s:s.stages[0]==UNCONFIRMED and s.stages[1]==ABSENT,
    'expired_unrecovered_successor':lambda s:s.expired and s.stages[0]==UNCONFIRMED and s.stages[1]==READY,
    'payroll_uncertain_with_notification_successor':lambda s:s.stages[1]==UNCONFIRMED and s.stages[2]==READY,
    'initial_reference_lost':lambda s:s.stages[0]==READY and not (s.pending & 1) and not (s.known & 1),
    'notification_reference_lost':lambda s:s.stages[1]==COMPLETED and s.stages[2]==READY and not (s.pending & 16) and not (s.known & 16),
}
MUTATIONS={'split_commit':'atomic_handoff_issuance','stale_grant':'rotation_requires_current_grant','expired_rotation':'rotation_requires_live_unadmitted_stage','admitted_rotation':'rotation_requires_live_unadmitted_stage','live_reconcile':'reconciliation_requires_quiescence','stale_reference':'admission_requires_current_reference'}


def explore(mutation='none'):
    start=State();parents={start:None};q=deque([start]);edges=0;violations={};witnesses={}
    def trace(s):
        result=[]
        while parents[s] is not None:
            s,a=parents[s];result.append(a)
        return list(reversed(result))
    while q:
        s=q.popleft()
        for k,v in state_invariants(s).items():
            if not v and k not in violations: violations[k]=trace(s)
        if mutation=='none':
            for k,p in WITNESSES.items():
                if k not in witnesses and p(s):witnesses[k]=trace(s)
        for a,t in steps(s,mutation):
            edges+=1
            for k,v in edge_invariants(s,a,t).items():
                if not v and k not in violations:violations[k]=trace(s)+[a]
            if t not in parents:parents[t]=(s,a);q.append(t)
    return {'states':len(parents),'transitions':edges,'violations':violations,'witnesses':witnesses}


def run_models():
    return {'normal':explore(),'negative_controls':{m:explore(m) for m in MUTATIONS}}
