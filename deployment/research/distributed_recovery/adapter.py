"""Lab-only staged API integration. No production migration or automatic retry."""
import hashlib
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from fastapi import HTTPException, Request
from opaqra_core.handoff import ResourceIdentity
from deployment.research.atomic_handoff.receiver import AtomicReceiver, POLICY
from deployment.research.reference_delivery.recovery import ReferenceRecovery

API_SHA = '5136dec6fe34d19928240634b7edc826cf064bb88d2be91cb83c7c6efdfef9b3'

def identity(role, private, public):
    resource = role.upper()+'_SERVICE'
    sender,_=POLICY[resource]
    ident=object.__new__(ResourceIdentity)
    ident.resource_id=resource
    ident.signing_key=serialization.load_pem_private_key((Path(private)/'signing.pem').read_bytes(),None)
    ident.encryption_key=serialization.load_pem_private_key((Path(private)/'encryption.pem').read_bytes(),None)
    key=serialization.load_pem_public_key((Path(public)/(sender.removesuffix('_SERVICE').lower()+'_signing.pem')).read_bytes())
    return ident,key

def receiver_for(role, state, private, public, create=False):
    ident,key=identity(role,private,public)
    factory=AtomicReceiver.create if create else AtomicReceiver
    return factory(Path(state)/'stages.db',ident,key)

def install_recovery(app, receiver, admin, agent, nonce_db):
    recovery=ReferenceRecovery(receiver,admin,agent,nonce_db)
    @app.post(recovery.path)
    async def recover_reference(request: Request):
        if request.url.query:
            raise HTTPException(400,'Query parameters not supported')
        try:
            reference=recovery.recover(await request.body(),request.headers)
        except (ValueError,TypeError):
            raise HTTPException(403,'Recovery rejected') from None
        return {'reference':reference,'stage':receiver.identity.resource_id.removesuffix('_SERVICE'),'resource':receiver.identity.resource_id}

def render_api(source, fault=True):
    """Exact source guard; render only an isolated copy. Fault after downstream reply."""
    if hashlib.sha256(source.encode()).hexdigest()!=API_SHA:
        raise ValueError('Unexpected staged API preimage')
    old='registry = BoundedStageRegistry(\n    STATE / "stages.db",\n    RESOURCE\n)'
    new='''from deployment.research.distributed_recovery.adapter import receiver_for, install_recovery

receiver = None
if ROLE == "hr":
    registry = BoundedStageRegistry(STATE / "stages.db", RESOURCE)
else:
    receiver = receiver_for(ROLE, STATE, Path("/keys/private"), Path("/keys/public"))
    registry = receiver.registry'''
    assert source.count(old)==1
    source=source.replace(old,new,1)
    start=source.index('        protected_data = legacy.receive(')
    end=source.index('\n\n\n@app.post(',start)
    source=source[:start]+'''        try:
            reference = receiver.receive(
                body.get("envelope", {}), payload["workflow_id"],
                digest_ticket(ticket), payload["principal"], payload["expires_at"]
            )
        except (ValueError, TypeError):
            raise HTTPException(409, "Handoff rejected") from None
        return {"reference": reference, "stage": ROLE.upper(), "resource": RESOURCE}
'''+source[end:]
    source+='''\nif receiver is not None:
    install_recovery(app, receiver, legacy.admin_public,
                     legacy.public_key("agent_signing.pem"), STATE / "stage_nonces.db")
'''
    if fault:
        target='            registry.complete(workflow_id)'
        assert source.count(target)==2
        source=source.replace(target,'            # Disposable lab-only fault: downstream HTTP response received, sender completion skipped.\n            raise RuntimeError("LAB_CONTROLLED_POST_HANDOFF_FAILURE")\n'+target,1)
    compile(source,'stage_api.py','exec')
    return source
