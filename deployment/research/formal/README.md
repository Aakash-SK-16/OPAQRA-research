# OPAQRA 28.6.1: bounded finite-state verification

Run from the research worktree (after phases 28.5.1–28.5.5):

```
PY="$HOME/Desktop/OPAQRA/.venv/bin/python"
"$PY" -B deployment/research/formal/run_formal.py --execute
"$PY" -B deployment/research/formal/run_formal.py --summary
```

No Docker, network, LLM, real keys, tickets, or runtime databases are used. The
source-level probes use temporary state and generated keys. The report records
source hashes (not source equivalence), the explored states, edges, shortest
witness and counterexample traces, and test counts. Reports are written as new
private files under ~/.opaqra-research/formal-model. Exit nonzero on failed tests
or normal-model invariant violations. A killed or interrupted run is not a
completed report. Run tests alone with test_formal.py.

## Models and boundaries

`model.py` uses breadth-first search over explicitly enumerable finite state
spaces until the reachable graph is exhausted. All three models are separate;
this is not a compositional proof. The workflow state consists of three stage
statuses, three admission counts, two durable handoff records, reference
knowledge and pending responses, two interruption flags, one abstract expiry
flag, notification outbox count, and receipt flag. Start state is empty. The
quota model has four distinct workflows in one fixed principal/resource/action
scope, a monotonic discrete clock 0..4, a two-tick abstract sliding window, and
a limit of three. This represents boundary semantics, not a 300-second time
simulation. The capability model represents one capability ID and one store.

Nine named invariants: seven workflow invariants (one admission per stage,
status/admission consistency, causal predecessor admission, durable handoff
registration, causal reference delivery, atomic notification outbox,
completion-only receipt), one quota invariant, one capability admission
invariant. Two notifications are a property of the selected synthetic fixture,
not a general cardinality requirement for all workloads. The model assumes
trusted resource identities, correct cryptography, durable non-rollback state,
valid authenticated and scoped requests for successful transitions, no leaked
successor references, and one envelope per workflow edge. Unauthorized
requests do not create state changes in this abstraction; actual scope and proof
checks are sampled in source-level tests, not proven for all byte strings.
Recovery tools, multiple concurrent distributed workflows, arbitrary clocks,
network/HTTP parsing, external notification delivery, process crashes at every
instruction, proof nonce cleanup, transport identity and inference leakage are
not modeled. Expiry is one global flag that prevents new starts/admissions and
some handoff/receipt operations; in-flight effects may finish. The actual
independent ticket/reference/envelope lifetimes are not modeled exactly.

Negative controls deliberately permit duplicate consumption, premature receipt,
budget bypass or duplicate capability admission in the models only. Each must
produce its expected invariant violation. No deployed security mechanism is
weakened. The concrete tests are independent examples, not a refinement proof
linking every Python implementation transition to the model. CapabilityAdmission
is a research prototype, not a deployed API. Model findings do not establish
unconditional security, liveness, exactly-once business effects, or absence of
side channels.

## Recovery findings

The workflow model deliberately splits recipient replay registration from stage
issuance, and sender completion from reference response delivery. It reaches a
state where the receiver registered an envelope but stopped before issuing the
stage, and a state where a successor exists but its reference was lost. These
are witnesses of possible interrupted workflows, not violations of the nine
listed safety properties. The actual core probe calls HandoffEngine.open,
intentionally omits StageRegistry.issue, then verifies that replay is denied
and no stage exists. This is a controlled interruption between calls, not a
SIGKILL or live network failure test. Existing selected recovery procedures
are excluded, so the witness is not a proof that every recovery route fails.
Next research: transactional inbox registration and issuance, durable outcome
recovery and fault injection across commit boundaries.
