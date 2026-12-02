# Phase 28.6.5 — Recovery-model verification

Run from the research worktree with the existing OPAQRA virtual environment. No Docker, original runtime state, ticket or private key is needed. This package adds files only.

```
PY="$HOME/Desktop/OPAQRA/.venv/bin/python"
"$PY" -B deployment/research/recovery_model/run_model.py --check
"$PY" -B deployment/research/recovery_model/run_model.py --execute
"$PY" -B deployment/research/recovery_model/run_model.py --summary
```

The source guard requires 11 selected source hashes and the rendered fault-injection API hash to match the Phase 28.6.4 report (project opaqra-recovery-87bde32df45c). It records the additional test/model hashes; these are not independently pinned. It does not authenticate the user's report, all Docker layers, or the host environment. The four offline suites use temporary databases and keys and must pass with the expected counts (8+13+15+10=46). The runner writes a new private JSON report to `~/.opaqra-research/recovery-model/`. Do not upload keys or lab directories.

## Model boundary

Finite explicit-state breadth-first search over a single three-stage workflow, with fixed trusted scope, authentic proofs/tickets/handoffs/grants, at most two Payroll reference rotations, and abstract monotone expiry. It abstracts both normal sender completion and the controlled failure branch. The administrator checks the actual predecessor and successor evidence while service writers are stopped; the model does not extend the trusted HR-to-Payroll coordinator to other edges. Reference knowledge retains stale versions (including potentially delayed responses). A stale grant cannot rotate a second time. Aborted atomic transactions are self-loop edges because no durable state changes. Transitions count includes these edges and may include multiple labels to the same state. Delivery/loss are nondeterministic, and stopping/restarting services does not imply successful progress. Time is abstract: grant expiry independent, stage/ticket expiry combined; the model conservatively does not represent all real clock and scheduling cases. Reference generation is symbolic, with unique generations rather than random bytes. It does not model authentication cryptography, nonce cleanup, query parameters, races outside the atomic transition abstraction, durable disk/power failure, quotas across concurrent workflows, legacy capability prototype, or compromised identities/storage. Scope and expiry are fixed/abstract rather than full concrete claims; the concrete suites cover actual signed scope and expiry checks.

## Properties and controls

Eight state invariants plus six transition checks. The negative controls weaken only the abstract model, never the real implementation: split handoff commit, stale grant acceptance, expired rotation, rotation after admission, reconciliation without quiescence, stale reference admission. Each must produce its targeted counterexample. Successful receipt witnesses include uncertain HR reconciled and one or two rotations (the latter after a lost first rotation response). Remaining reachability witnesses include loss of initial HR or Notification response, an uncertain sender with no successor, expiry before recovery, and uncertain Payroll with committed Notification. They are reachable states, not a proof of deadlock for all possible continuations or a general impossibility theorem. The test suite and prior live report provide supporting implementation evidence, not formal refinement or liveness proof.

The old Phase 28.6.1 results remain historical. Do not add state or transition totals across revisions as if independent measurements.
