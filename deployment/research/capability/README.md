# Phase 28.5.5 — Capability authorization semantics

This isolated research prototype imports the actual RC1 `opaqra_core.key.CapabilityVerifier` and adds a durable single-use admission gate. It does not change `key.py`, the staged workflow API, the V2 integration laboratory, or any existing runtime state.

Run from the research worktree root:

```
"$HOME/Desktop/OPAQRA/.venv/bin/python" -B deployment/research/capability/test_admission.py
```

The tests provision fresh keys and temporary databases; no network, Docker or original keys are used. Expected: 14 tests pass. The original `test_key.py` was also run against the uploaded RC1 source (8 original assertions passed).

## Semantics and trust boundary

- Verification is a repeatable check of signature, time and scope; it does not consume the capability.
- Admission is a durable single-use claim for a signed capability UUID, under one configured issuer and resource. Resource and trusted public key are selected locally. The caller must supply an independently authenticated agent identity and server-selected operation/record/function; this library does not implement proof-of-possession or policy selection.
- Explicit one-time provisioning creates a new store, refusing overwrite. An existing store is opened in read/write mode without auto-creation; issuer and resource identity must match. Store integrity, access control, durability and prevention of rollback/replacement are trusted assumptions. Do not provision a replacement under the same active issuer to recover lost replay history.
- A transaction serializes admissions, rechecks lifetime, inserts by capability ID, and returns success only after commit. Denied claims do not consume a valid capability. Storage failure denies admission; a lost response after commit may leave a consumed capability.
- Two independently issued capabilities for the same operation may each be admitted. This is at-most-one admission per capability, not at-most-one business effect per operation or exactly-once execution. No cleanup of admission rows is implemented; retention and issuer rotation need a design.
- In this prototype, capability consumption and business effects are not one transaction. A crash after admission can leave an operation unfinished; automatic retry is unsafe without an idempotent operation ledger or transactional recovery. This is a next-step research issue.
- The staged authorization ticket intentionally authorizes several stages in one workflow. It is not the legacy single-use capability; do not consume the ticket globally on its first stage. Existing staged reference consumption and per-resource admission rules remain unchanged.
- The legacy service callers must be inspected before considering adoption. No new deployment or migration is authorized by these files.
