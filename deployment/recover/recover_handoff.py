"""Offline, administrator-approved rotation of a lost, unadmitted Payroll reference."""
import json, os, secrets, time, uuid
from contextlib import closing
from rotate_expired_hr import canonical, digest, connect, require_stopped, sign


def snapshot(conn, wid):
    row = conn.execute('SELECT status, expires_at, reference_hash, ticket_hash, principal FROM stages WHERE workflow_id=?', (wid,)).fetchone()
    count = conn.execute('SELECT COUNT(*) FROM bound_admissions WHERE workflow_id=?', (wid,)).fetchone()[0]
    outbox = conn.execute('SELECT status, COUNT(*) FROM outbox WHERE workflow_id=? GROUP BY status ORDER BY status', (wid,)).fetchall()
    return row, count, outbox


def read_state(state, role, wid):
    with closing(connect(state, role)) as c:
        c.execute('BEGIN')
        return snapshot(c, wid)


def rotate(state, ticket, hr_ref, admin, admin_public, agent_public_bytes, bundle, now=None):
    # Caller must stop all staged resource writers before entering this function.
    now = time.time() if now is None else now
    claims = ticket['payload']
    admin_public.verify(bytes.fromhex(ticket['signature']), canonical(claims))
    wid = str(uuid.UUID(claims['workflow_id']))
    expected = {'protocol':'OPAQRA-STAGED-V1','workflow_id':wid,'principal':'AGENT001',
                'department':'Engineering','operation':'prepare_bonus_notifications','bonus_percent':10,
                'agent_key_fingerprint':digest(agent_public_bytes)}
    if any(claims.get(k)!=v for k,v in expected.items()) or not claims['issued_at'] <= now < claims['expires_at']-20:
        raise ValueError('Authorization invalid or too close to expiry')
    th = digest(canonical(ticket))
    principal = claims['principal']
    hr, ha, ho = read_state(state,'hr',wid)
    if not hr or hr[0]!='COMPLETED' or hr[2]!=digest(hr_ref.encode()) or hr[3:]!=(th,principal) or ha!=1 or ho:
        raise ValueError('HR completion evidence insufficient')
    if read_state(state,'notification',wid)!=(None,0,[]):
        raise ValueError('Notification evidence exists')
    with closing(connect(state,'payroll','rw')) as c:
        c.execute('BEGIN IMMEDIATE')
        old, pa, po = snapshot(c,wid)
        if not old or old[0]!='READY' or old[1]<=now or old[3:]!=(th,principal) or pa or po:
            raise ValueError('Payroll is not an active, unadmitted successor')
        c.execute('''CREATE TABLE IF NOT EXISTS handoff_recovery_receipts (
          workflow_id TEXT PRIMARY KEY, receipt_json TEXT NOT NULL)''')
        if c.execute('SELECT 1 FROM handoff_recovery_receipts WHERE workflow_id=?',(wid,)).fetchone():
            raise ValueError('Reference already recovered')
        ref = 'opq_stage_'+secrets.token_urlsafe(32)
        nh = digest(ref.encode())
        # Never extend the existing reference or ticket validity.
        expiry = min(old[1],claims['expires_at'])
        if expiry-now<20:
            raise ValueError('Insufficient remaining reference validity')
        receipt = sign(admin, {'protocol':'OPAQRA-HANDOFF-RECOVERY-V1','recovery_id':str(uuid.uuid4()),
            'workflow_id':wid,'resource':'PAYROLL_SERVICE','action':'rotate_lost_unadmitted_reference',
            'old_reference_hash':old[2],'new_reference_hash':nh,'ticket_hash':th,'expires_at':expiry})
        admin_public.verify(bytes.fromhex(receipt['signature']),canonical(receipt['payload']))
        fd=os.open(str(bundle),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:
            json.dump({'ticket':ticket,'reference':ref,'receipt':receipt},f)
            f.flush(); os.fsync(f.fileno())
        dfd=os.open(str(bundle.parent),os.O_RDONLY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
        changed=c.execute('''UPDATE stages SET reference_hash=? WHERE workflow_id=? AND status='READY'
          AND reference_hash=? AND ticket_hash=? AND principal=? AND expires_at>?''',
          (nh,wid,old[2],th,principal,now)).rowcount
        if changed!=1: raise ValueError('Payroll changed during rotation')
        c.execute('INSERT INTO handoff_recovery_receipts VALUES (?,?)',(wid,canonical(receipt).decode()))
        c.commit()
    return ref
