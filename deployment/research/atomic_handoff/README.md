# Phase 28.6.2 — atomic receiver-side handoff (research prototype)

Apply only in `OPAQRA-core-hardening`, after Phase 28.6.1. This is not a production migration. It requires the original RC1 handoff.py and stage_registry.py (unchanged through 28.6.1). `receiver-core.patch` extracts the authentication/decryption portion of HandoffEngine.open and the stage insertion portion of StageRegistry.issue into internal helpers; legacy public call signatures and the separate legacy replay store remain. Original open now records its consumption timestamp after authentication. The existing BoundedStageRegistry admission and completion methods are reused in the research receiver.

```sh
git apply --check deployment/research/atomic_handoff/receiver-core.patch && \
git apply deployment/research/atomic_handoff/receiver-core.patch
PY="$HOME/Desktop/OPAQRA/.venv/bin/python"
"$PY" -B deployment/research/atomic_handoff/test_receiver.py && \
"$PY" -B test_handoff.py && \
"$PY" -B test_stage_bound.py && git diff --check
```

AtomicReceiver requires an explicitly provisioned fresh private database. It refuses existing DBs at creation and missing/legacy DBs on opening. It is not a migration utility and does not import old replay history. The caller must already have verified a signed administrator ticket and pass the bound workflow, ticket digest, principal and expiration; the sender verification key must be locally trusted and pinned. The recipient role selects its predecessor and allowed action. The helper is internal: authentication alone is not permission to execute or to return plaintext to an agent. Do not expose it as an HTTP endpoint.

Authentication/decryption precedes BEGIN IMMEDIATE. The transaction rechecks expiration, inserts a unique replay record and the original stage issuance row using the same connection and a deferred foreign key, and commits once. The original stage reference is generated randomly and only its hash is persisted. Receipt of a new handoff is not a quota admission: BoundedStageRegistry.consume still applies the unchanged limit. Same envelope replay and a new envelope for an existing workflow are rejected. SQLite DELETE journal and FULL synchronization are used for the receiver transaction. Assumes trusted local filesystem and storage; no external DB or power-loss guarantee.

The new test suite uses temporary synthetic identities/data, eight concurrent calls, an injected SQLite trigger error and spawned child processes that terminate with os._exit(73) after replay insertion, after stage insertion, and after commit. The first two must leave neither row and allow retry of the same unexpired envelope. The third must leave both rows and reject replay. This is process crash simulation, not Docker, network loss or physical power failure. Post-commit reference response recovery is intentionally not implemented. No persistent raw reference cache is added. Sender-side uncertain state, outbox delivery, authorization renewal, transport security, and full transactional deployment remain separate. Existing RC1 databases must never be pointed at the prototype. No Docker rebuild is needed. Rerunning the old source-verified RC1 benchmark against this modified tree will intentionally fail its source hash check. Prior abstract formal report refers to prior source hashes; do not reinterpret it as verification of this version.

Validation in isolated Linux Python 3.13.5/cryptography 46.0.4: 13 new unittest tests, 12 original handoff checks, 9 original bound checks. Mac validation pending.
