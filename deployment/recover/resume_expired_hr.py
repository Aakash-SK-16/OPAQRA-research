"""Resume one recovered HR workflow with the existing host SDK. No automatic retry."""
import argparse
import json
import stat
import sys
import time
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from rotate_expired_hr import ROOT, canonical, digest

sys.path.insert(0, str(ROOT))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('bundle', type=Path)
    p.add_argument('--execute', action='store_true', required=True)
    args = p.parse_args()
    try:
        if args.bundle.is_symlink() or not args.bundle.is_file() or stat.S_IMODE(args.bundle.stat().st_mode) & 0o077:
            raise ValueError('Unsafe bundle permissions')
        b = json.loads(args.bundle.read_text())
        ticket, ref, receipt = b['ticket'], b['reference'], b['receipt']
        pub = serialization.load_pem_public_key((ROOT/'deployment/flow-keys/public/admin_signing.pem').read_bytes())
        for signed in (ticket, receipt):
            pub.verify(bytes.fromhex(signed['signature']), canonical(signed['payload']))
        r = receipt['payload']
        if (r['protocol'] != 'OPAQRA-RECOVERY-V1' or r['resource'] != 'HR_SERVICE' or r['action'] != 'rotate_expired_unadmitted_hr'
            or r['workflow_id'] != ticket['payload']['workflow_id'] or r['new_reference_hash'] != digest(ref.encode())
            or r['new_ticket_hash'] != digest(canonical(ticket)) or time.time() >= min(r['reference_expires_at'], ticket['payload']['expires_at'])):
            raise ValueError('Invalid or expired recovery bundle')
        from sdk.staged_client import StagedWorkflowClient
        client = StagedWorkflowClient(ticket)
        seen = {ref}
        for stage, method, next_stage in [('HR',client.execute_hr,'PAYROLL'),('PAYROLL',client.execute_payroll,'NOTIFICATION'),('NOTIFICATION',client.execute_notification,'COMPLETED')]:
            status, result = method(ref)
            print(stage, 'HTTP', status)
            if status != 200 or result.get('stage') != next_stage or result.get('reference_status') != 'consumed':
                raise ValueError('Unconfirmed operation')
            if next_stage == 'COMPLETED':
                if result.get('status') != 'completed' or result.get('notifications') != 'prepared':
                    raise ValueError('Unconfirmed completion')
            else:
                ref = result.get('reference')
                if not isinstance(ref,str) or not ref.startswith('opq_stage_') or ref in seen or result.get('resource') != next_stage+'_SERVICE':
                    raise ValueError('Unexpected successor reference')
                seen.add(ref)
        print('RECOVERED WORKFLOW COMPLETED; notifications prepared only')
        return 0
    except Exception as exc:
        print('RESUME HALTED:', type(exc).__name__, '- reconcile before any further action')
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
