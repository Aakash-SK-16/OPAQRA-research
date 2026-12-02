"""Read-only views; no private keys, reference values or workflow IDs in API."""
from pathlib import Path
from datetime import datetime, timezone
from fastapi import APIRouter
from deployment.recover.reconcile import scan
from deployment.ledger import ledger, trust

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / 'deployment/stage-state'
KEYS = ROOT / '.opaqra_lab/ledger'
router = APIRouter()

def stamp():
    return datetime.now(timezone.utc).isoformat()

@router.get('/api/recover')
def recover_view():
    try:
        result = scan(STATE)
        return {'timestamp': stamp(), 'complete_snapshot': result['complete_snapshot'],
                'summary': result.get('summary'), 'workflow_count': result.get('workflow_count'),
                'unreadable_registries': result.get('unreadable_registries', []),
                'warning': result['warning']}
    except Exception:
        return {'timestamp': stamp(), 'complete_snapshot': False, 'summary': None,
                'workflow_count': None, 'unreadable_registries': [], 'warning': 'Reconciliation unavailable; no recovery decision can be made.'}

@router.get('/api/ledger')
def ledger_view():
    base = {'timestamp': stamp(), 'checkpoint': '', 'fingerprint': '',
            'status': 'UNAVAILABLE', 'resources': None, 'message': ''}
    try:
        try:
            pin = trust.read_pin(KEYS)
        except FileNotFoundError:
            base.update(status='UNCONFIGURED', message='No local audit trust record. Explicit enrollment required in the trusted terminal.')
            return base
        base.update(checkpoint=pin['checkpoint'], fingerprint=pin['fingerprint'])
        resources = trust.verify_pin(STATE, KEYS, pin)
        base.update(status='VERIFIED_PREFIX', resources=resources,
                    message='Pinned checkpoint prefix verified. Unsealed events are not authenticated.')
    except (ledger.LedgerError, ValueError, TypeError, KeyError):
        base.update(status='VERIFICATION_FAILED', message='Trust record, checkpoint or Trace verification failed. Inspect using the trusted terminal.')
    except Exception:
        base.update(message='Verification unavailable. Inspect checkpoint and Trace database availability in the terminal.')
    return base
