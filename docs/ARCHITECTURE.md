# Architecture and threat model

## Protected execution

The administrator authorizes a synthetic Engineering bonus workflow for AGENT001 with the approved 10% operation policy. The agent signs requests and presents the authorized ticket. HR issues a short-lived opaque reference; executing that reference selects eligible employees locally. HR passes protected data to Payroll through a signed encrypted handoff. Payroll calculates bonuses locally and hands off protected data to Notification, which prepares local pending outbox entries. The agent receives stage/resource labels and short-lived references, followed by completion status. The local model does not receive the underlying records in the tested tool responses.

Each resource has separate local data and registry state. HR holds identifiers, department and eligibility; Payroll holds identifiers and salary; Notification holds identifiers, names and email, and receives protected bonus information for notification preparation. Resource owners are trusted with the data necessary for their computations.

## Security boundaries

- Ed25519 signatures authenticate administrator tickets, agent request proofs and resource handoffs. Proofs bind requests to their context and include replay protection. References are hashed in persistent resource registries and scoped to the ticket, principal and resource operation. References expire and are consumed on admission.
- Resource-to-resource handoffs use X25519, HKDF-SHA256 and AES-GCM, with signed envelope metadata. Encrypted payloads are not passed through the AI model. This is not homomorphic encryption, secure multiparty computation or confidential computing hardware; trusted resources decrypt and process their inputs.
- Bound enforces a resource-local operation quota (three admissions per rolling 300 seconds in the demonstrated configuration). It is not differential privacy or a formal disclosure budget. Failed admitted operations may retain their charge.
- Isolated-agent and MCP pathways narrow resource access. They do not make the host, Docker daemon, administrator or resource owners untrusted. The independent host MCP client is not a sandbox.
- Trace is best-effort security telemetry. Ledger verifies administrator-signed, hash-linked event prefixes using a locally pinned public fingerprint and checkpoint digest. Unsealed events, pre-seal modifications and total compromise of trusted keys/storage are outside its guarantees.

## Recovery semantics

Recover reconciles separately read resource registries; it is not a globally atomic snapshot. Stop competing writers before using findings as the basis for administrative repair. The tested cases include rotation of an expired, unadmitted HR reference; retrieval of a signed Notification completion receipt after post-commit process termination; and administrator-approved rotation of an unadmitted Payroll successor reference after a committed HR response body was discarded. The latter retains the original ticket and its expiry. These are controlled cases, not a general exactly-once guarantee.

Arbitrary in-flight interruptions, distributed transaction atomicity, and full handoff replay/issuance crash consistency remain open. Never automatically rerun uncertain operations. The outbox is a synthetic preparation mechanism, not an email delivery system.

## Threat model and exclusions

The prototype tests invalid proofs, wrong signing keys, altered tickets, request replay, cross-resource and consumed references, duplicate initialization and premature completion receipts. It assumes uncompromised trusted resource services, host/admin and appropriate key storage. A compromised authorized agent may still invoke allowed actions within its policy and quota. Opaque references do not guarantee unlinkability; timing, metadata, allowed outputs and inference can reveal information. Local database contents are not generally encrypted at rest by this architecture. Logical payload clearing is not secure erasure. Recipient-key compromise can undermine historical handoff confidentiality. No formal proof, comprehensive penetration test, internet-facing deployment hardening or production certification is claimed.
