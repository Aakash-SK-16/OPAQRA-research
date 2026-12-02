# OPAQRA

**Opaque + Architecture — Compute without revealing.**

A resource-owned opaque reference architecture for confidential AI agent workflows. Developed by **Aakash SK** ([ORCID](https://orcid.org/0009-0000-7624-1984)).

> Research prototype; source release candidate. Use synthetic data only. Not production-ready, peer-reviewed or a general privacy guarantee. The public repository, DOI and preprint have not been assigned yet.

OPAQRA investigates how an agent can coordinate predefined authorized stages without receiving measured raw confidential fields. Resources independently enforce signed authorization, scoped short-lived references, persistent admission budgets and encrypted handoffs. Hardened research adapters explore atomic recipient-side issuance and restricted reference-delivery recovery.

```mermaid
flowchart TD
    A[Trusted administrator] -->|Signed ticket| B[Agent / SDK / MCP]
    B -->|Signed calls and opaque references| C[HR / eligibility]
    B --> D[Payroll / calculation]
    B --> E[Notification / preparation]
    C -->|Encrypted authenticated handoff| D
    D -->|Encrypted authenticated handoff| E
    C --- F[(HR private facts)]
    D --- G[(Payroll private facts)]
    E --- H[(Recipient private facts)]
    E --> I[Pending synthetic notifications]
```

The diagram is logical, not a claim that every historical API path uses the hardened research adapters. No email or payment is sent by the representative synthetic workflow. See `docs/ARCHITECTURE.md` for historical architecture, and `deployment/research/atomic_handoff/`, `reference_delivery/`, `distributed_recovery/` and `recovery_comparison/` for the later research components.

## Evaluation highlights

| Result | Scope |
|---|---|
| 150 historical comparative workflows | Original staged release; raw, least-disclosure and resource-count-matched controls |
| 156 exact-output multi-workload executions | Four synthetic policies, local and HTTP adapters |
| 360 timing-leakage executions | One private bit; two same-host datasets, not proof of no leakage |
| 3,576 recovery-model states; 10,878 transitions | Bounded model, no normal-model violations |
| 240 recipient-component trials | Authenticated durable retrieval versus rotation; simulated response loss |
| 78/78 regression tests | Original portable package, fresh same-host Python environment; not all experiments rerun |

The least-disclosure comparator already avoids the measured direct field exposure. Historical median API latency was 25.790 ms for the resource-count-matched control versus 121.391 ms for OPAQRA. The newer recipient-only comparison observed old-reference acceptance of 30/30 versus 0/30 for durable retrieval and rotation; a still-valid reference in the retrieval control is expected behavior. See [Research evidence](RESEARCH.md) for boundaries.

## Getting started

A clean, isolated Python environment is recommended for component tests. The historical host requirements are pinned directly in `deployment/setup/requirements-host.txt` but their transitive dependencies and container images are not fully locked. The tested reference host was macOS ARM64, Python 3.14.6. Full clean deployment has not yet been demonstrated for this assembled release candidate.

For the full historical demo, follow [Installation](docs/INSTALLATION.md). Use a separate clean local Docker daemon, Python 3.12+, Node/npm and local Ollama with `qwen3:4b`. Never reuse a working deployment's keys or databases. After reviewing the setup script, use `bash setup.sh --check --legacy` as a read-only preflight; execute provisioning only on the isolated environment. The historical and hardened research adapters are distinct; do not claim a new integrated production deployment.

See [Release validation](release/VALIDATION.md) for isolated component tests. Historical documentation may contain pre-release statements; current root documentation takes precedence. Original root README and SECURITY are preserved in `release/historical/`. No paid API is required for the documented synthetic tests. Network access may be needed to install dependencies. Do not expose the local services or the operator frontend publicly.

## Project layout

- `opaqra_core/`, `services/`, `sdk/`, `agents/`: protocol, services and clients.
- `deployment/research/`: hardening, experiments and bounded models.
- `deployment/setup/`, `deployment/launch/`: historical provisioning and supervision.
- `frontend/`, `monitoring/`: Lens dashboard and read-only monitoring components; operator paths also exist in the larger demo.
- `docs/`: historical installation, architecture and evaluation context.

## Citation and license

See `CITATION.cff` for author metadata. Planned version: `v1.0.0-research.1` (unpublished). Original software is licensed under [Apache-2.0](LICENSE); see [COPYRIGHT.md](COPYRIGHT.md). No public tag, DOI or preprint identifier has been assigned. Third-party components retain their original terms; see [Third-party review](THIRD_PARTY_NOTICES.md). Manuscript, figures, models and data are separately scoped. See [Security](SECURITY.md) for reporting and trust assumptions.
