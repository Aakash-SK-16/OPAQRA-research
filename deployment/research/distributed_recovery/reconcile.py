"""Trusted-host coordinator for a quiesced, freshly provisioned research lab only.
The caller must stop and verify all lab writers before invoking this function.
No production DB migration; no protected payload reads or business re-execution.
"""
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from opaqra_core.handoff import canonical
from deployment.research.reference_delivery.recovery import signed_payload, valid_interval, digest, PROTOCOL


def connect(path, mode):
    return sqlite3.connect(Path(path).resolve().as_uri()+'?mode='+mode,uri=True,timeout=5)


def state(conn, wid):
    row=conn.execute('SELECT status,reference_hash,ticket_hash,principal,expires_at FROM stages WHERE workflow_id=?',(wid,)).fetchone()
    admissions=conn.execute('SELECT principal,resource,action FROM bound_admissions WHERE workflow_id=?',(wid,)).fetchall()
    out=conn.execute('SELECT count(*) FROM outbox WHERE workflow_id=?',(wid,)).fetchone()[0]
    return row,admissions,out


def reconcile_hr(state_dir, ticket, admin, agent_public_bytes):
    """Only HR->Payroll, under externally enforced quiescence. Return signed grant.
    Recipient committed evidence is trusted local DB state, not a remote proof.
    """
    claims=signed_payload(ticket,admin.public_key()); now=time.time()
    end=valid_interval(claims,now,300)
    expected={'protocol':'OPAQRA-STAGED-V1','principal':'AGENT001','department':'Engineering',
              'operation':'prepare_bonus_notifications','bonus_percent':10,'agent_key_fingerprint':digest(agent_public_bytes)}
    if any(claims.get(k)!=v for k,v in expected.items()): raise ValueError('Ticket policy mismatch')
    wid=claims['workflow_id']; th=digest(canonical(ticket)); principal=claims['principal']
    if not isinstance(wid,str) or not wid: raise ValueError('Bad workflow')
    root=Path(state_dir)
    with closing(connect(root/'notification/stages.db','ro')) as n, closing(connect(root/'payroll/stages.db','ro')) as p, closing(connect(root/'hr/stages.db','rw')) as h:
        n.execute('BEGIN');p.execute('BEGIN');h.execute('BEGIN IMMEDIATE')
        try:
            if state(n,wid)!=(None,[],0): raise ValueError('Downstream state exists')
            if p.execute('SELECT resource FROM atomic_receiver').fetchall()!=[('PAYROLL_SERVICE',)]: raise ValueError('Wrong recipient store')
            successor,pa,po=state(p,wid)
            if not successor or successor[0]!='READY' or successor[2:4]!=(th,principal) or pa or po or not time.time()+5<successor[4]<=end:
                raise ValueError('Successor not eligible')
            if p.execute('SELECT sender FROM atomic_handoffs WHERE workflow_id=?',(wid,)).fetchall()!=[('HR_SERVICE',)]: raise ValueError('Missing atomic evidence')
            predecessor,ha,ho=state(h,wid)
            if not predecessor or predecessor[0] not in ('UNCONFIRMED','PROCESSING','COMPLETED') or predecessor[2:4]!=(th,principal) or ha!=[(principal,'HR_SERVICE','identify_eligible')] or ho:
                raise ValueError('Predecessor not eligible')
            # Do not re-execute HR. The committed successor proves authenticated transfer.
            if predecessor[0]!='COMPLETED':
                if h.execute("UPDATE stages SET status='COMPLETED',payload='{}' WHERE workflow_id=? AND status=?",(wid,predecessor[0])).rowcount!=1: raise ValueError('Sender state changed')
            now=time.time(); expires=min(now+60,successor[4],end)
            if expires<=now: raise ValueError('Authorization expired')
            grant={'protocol':PROTOCOL,'workflow_id':wid,'ticket_hash':th,'principal':principal,
                   'resource':'PAYROLL_SERVICE','predecessor':'HR_SERVICE','predecessor_status':'COMPLETED',
                   'reference_hash':successor[1],'issued_at':now,'expires_at':expires}
            signed={'payload':grant,'signature':admin.sign(canonical(grant)).hex()}
            h.commit()
            return signed
        except BaseException:
            h.rollback();raise
