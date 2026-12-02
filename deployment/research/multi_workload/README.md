# Phase 28.7.1: multi-workload core reuse

Run from the research worktree using the original project's virtualenv. No Docker, Ollama, network, real data, or live state. Requires the 28.6.2 atomic receiver and migrated Proof V2. `--check` matches five source hashes from the live recovery report.

```
PY="$HOME/Desktop/OPAQRA/.venv/bin/python"
"$PY" -B deployment/research/multi_workload/run_workloads.py --check
"$PY" -B deployment/research/multi_workload/test_workloads.py
"$PY" -B deployment/research/multi_workload/run_workloads.py --execute 30
"$PY" -B deployment/research/multi_workload/run_workloads.py --summary
```

Four synthetic policies, three fixed five-record scenarios each (mixed, cap-crossing/boundary, none). HR example here is NOT the RC1 salary-threshold workflow: it uses engineering/performance flags, 10% floor; healthcare uses active plan/covered service flags, 80% capped at 50000 minor units; reimbursement uses approval/receipt flags, full amount capped at 20000; procurement uses supplier/request approval flags, full amount only up to 100000. Zero amount means no notification. No medical decision, real financial approval or notification dispatch. Exact expected amounts are independently authored literal fixtures. The oracle checks full message, recipient, ID and pending status, not only counts. The policy boundary tests include exact and above-cap values.

All roles reuse the existing HR_SERVICE, PAYROLL_SERVICE and NOTIFICATION_SERVICE protocol labels and action names. New local adapter with research-specific signed tickets, not the live stage API or deployed authorization protocol. Uses real ResourceRequestSigner/Verifier, BoundedStageRegistry, HandoffEngine and AtomicReceiver. Separate SQLite files provide logical data partitioning, NOT process isolation. The trusted harness has all keys and all DB access. No signed domain-specific completion receipt or recovery test; no liveness, transport or side-channel claim. Restricted response schema checked, not full information-flow proof.

Each trial creates fresh keys and state; setup and exact verification excluded from monotonic workflow time. Timing includes four local signed call/verification operations, database reads, handoffs and business computation. It excludes HTTP, Docker, LLM, quota waiting, admin signing and provisioning. Response bytes count canonical JSON response bodies, no headers. Rotate workload order and cycle scenarios. Repetition measures the same fixed fixtures, not independent enterprises. Do not combine with RC1 HTTP timings or claim throughput, statistical equivalence, or baseline superiority. Three admissions per workflow across three resources, no changes to core quotas. Fresh state per trial deliberately avoids rolling quota waits, not a quota stress test.

Reports in `~/.opaqra-research/multi-workload/`, mode 0600; raw per-trial timings retained, no keys, ticket, raw records, reference or notification content. Temporary trial state removed. Reports on caught errors include completed observations and exception class only, not an error traceback. Abrupt process death may leave no report. No production deployment or existing database changes.
