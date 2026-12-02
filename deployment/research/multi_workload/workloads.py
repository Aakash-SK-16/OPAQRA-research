"""Synthetic, non-production domain policies. Amounts are integer minor units."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Workload:
    name: str
    eligibility_fields: tuple
    amount_field: str
    message_label: str
    calculate: object

WORKLOADS = {
    'hr_bonus': Workload('hr_bonus', ('engineering', 'performance_qualified'), 'salary_minor', 'Bonus', lambda n: n//10),
    'health_coverage': Workload('health_coverage', ('plan_active', 'service_covered'), 'claim_minor', 'Coverage estimate', lambda n: min(n*80//100,50000)),
    'expense_reimbursement': Workload('expense_reimbursement', ('expense_approved', 'receipt_valid'), 'expense_minor', 'Reimbursement', lambda n: min(n,20000)),
    'procurement': Workload('procurement', ('supplier_approved', 'request_approved'), 'request_minor', 'Purchase authorization', lambda n: n if n<=100000 else 0),
}
AMOUNTS=(10000,25000,125000,90000,0)
# Each case contains eligible rows, plus rows failing one or both checks.
CASES={
    'mixed': ((1,1),(1,1),(1,0),(0,1),(1,1)),
    'boundary': ((0,0),(1,1),(1,1),(1,1),(0,1)),
    'none': ((0,1),(1,0),(0,0),(0,1),(1,0)),
}
# Independent literal golden results; not generated using calculate().
GOLDEN={
    'hr_bonus': {'mixed': {'R01':1000,'R02':2500}, 'boundary': {'R02':2500,'R03':12500,'R04':9000}, 'none':{}},
    'health_coverage': {'mixed': {'R01':8000,'R02':20000}, 'boundary': {'R02':20000,'R03':50000,'R04':50000}, 'none':{}},
    'expense_reimbursement': {'mixed': {'R01':10000,'R02':20000}, 'boundary': {'R02':20000,'R03':20000,'R04':20000}, 'none':{}},
    'procurement': {'mixed': {'R01':10000,'R02':25000}, 'boundary': {'R02':25000,'R04':90000}, 'none':{}},
}
GOLDEN_LABELS={'hr_bonus':'Bonus','health_coverage':'Coverage estimate','expense_reimbursement':'Reimbursement','procurement':'Purchase authorization'}

def fixture(case):
    for i, (flags, amount) in enumerate(zip(CASES[case], AMOUNTS), 1):
        yield f'R{i:02}', *flags, amount, f'Synthetic recipient {i}', f'recipient{i}@example.invalid'

def expected_rows(name,case):
    return [(record, f'recipient{int(record[1:])}@example.invalid',
             f'Synthetic recipient {int(record[1:])}: {GOLDEN_LABELS[name]} {amount} minor units.', 'PENDING')
            for record, amount in sorted(GOLDEN[name][case].items())]
