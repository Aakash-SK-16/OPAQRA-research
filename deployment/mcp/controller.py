"""One authorized workflow per stdio server process. No automatic retries."""
import threading
import time
import hmac

class WorkflowController:
    NEXT = {'START':'HR', 'HR':'PAYROLL', 'PAYROLL':'NOTIFICATION', 'NOTIFICATION':'COMPLETED'}
    METHODS = {'START':'start', 'HR':'execute_hr', 'PAYROLL':'execute_payroll', 'NOTIFICATION':'execute_notification'}

    def __init__(self, client, expiry):
        self.client = client
        self.expiry = expiry
        self.stage = 'START'
        self.reference = None
        self.seen = set()
        self.lock = threading.Lock()

    def run(self, stage, reference=None):
        with self.lock:
            if self.stage != stage or stage not in self.NEXT:
                return {'error':'INVALID_TRANSITION'}
            if time.time() >= self.expiry:
                return {'error':'AUTHORIZATION_EXPIRED'}
            if stage != 'START' and (not isinstance(reference,str) or not reference.isascii() or not hmac.compare_digest(reference,self.reference)):
                return {'error':'INCORRECT_REFERENCE'}
            # Mark uncertain before the network call. Never automatically retry.
            self.stage = 'HALTED'
            try:
                method = getattr(self.client,self.METHODS[stage])
                status, result = method() if stage == 'START' else method(reference)
                if status != 200:
                    return {'error':'RESOURCE_REJECTED', 'http_status':status}
                next_stage = self.NEXT[stage]
                if result.get('stage') != next_stage:
                    return {'error':'UNCONFIRMED_RESPONSE'}
                if stage != 'START' and result.get('reference_status') != 'consumed':
                    return {'error':'UNCONFIRMED_RESPONSE'}
                if next_stage == 'COMPLETED':
                    if result.get('status') != 'completed' or result.get('notifications') != 'prepared':
                        return {'error':'UNCONFIRMED_RESPONSE'}
                    self.stage = next_stage
                    self.reference = None
                    return {'stage':next_stage,'status':'completed','notifications':'prepared','reference_status':'consumed'}
                ref = result.get('reference')
                if (result.get('resource') != next_stage+'_SERVICE' or not isinstance(ref,str) or not ref.isascii() or not ref.startswith('opq_stage_') or ref in self.seen):
                    return {'error':'UNCONFIRMED_RESPONSE'}
                self.reference = ref
                self.seen.add(ref)
                self.stage = next_stage
                return {'stage':next_stage,'resource':next_stage+'_SERVICE','reference':ref}
            except Exception:
                return {'error':'EXECUTION_UNCONFIRMED'}
