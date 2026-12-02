# OPAQRA

**Opaque + Architecture · Compute without revealing.**

A research prototype for privacy-preserving distributed AI tool execution. OPAQRA lets an agent coordinate a synthetic enterprise workflow using operation-scoped opaque references, without returning the underlying employee records in the tested protected tool responses.

Developed by Aakash SK.

> Status: prototype release candidate. The original macOS deployment has been tested; a complete clean installation and publication-grade comparative evaluation are pending. Do not use with production employee data or real financial operations.

## Architecture

```mermaid
flowchart TD
    AI[Local Qwen3 model] --> AG[Agent runtime or MCP client]
    AG --> HR[HR resource]
    AG --> PAY[Payroll resource]
    AG --> NOT[Notification resource]
    HR -->|Encrypted authenticated handoff| PAY
    PAY -->|Encrypted authenticated handoff| NOT
    HR --- HDB[(HR private database)]
    PAY --- PDB[(Payroll private database)]
    NOT --- NDB[(Notification private database)]
    HR -.-> L[Read-only Lens monitoring]
    PAY -.-> L
    NOT -.-> L
```

Each stage owns its references and local state. The authorized example selects eligible Engineering employees, calculates approved 10% bonuses and prepares two synthetic notification entries. No email is sent. The model gateway and isolated agent are available in the staged architecture; the legacy execution console remains a separate demonstration path.

| Module | Purpose |
| --- | --- |
| Flux | Short-lived, scoped, single-use opaque references |
| Key | Signed authorization and request proof-of-possession |
| Flow | Resource-owned computation and encrypted handoffs |
| Bound | Persistent resource-local operation quotas |
| Trace | Security event telemetry |
| Recover | Reconciliation and controlled recovery |
| Ledger | Signed audit checkpoints and pinned-prefix verification |
| Lens | Local dashboard and benchmark report views |
| Launch | Foreground service supervision |
| Setup | Fresh-environment provisioning |

## Installation

For a fresh **separate macOS / Docker Desktop environment**, see [Installation](docs/INSTALLATION.md). Python 3.12+ is required by the setup controller (reference host 3.14.6), along with Node.js/npm, Docker Compose and local Ollama with `qwen3:4b` downloaded. Network access is needed for dependencies. No paid API is required for the demonstrated workflow.

From the checked-out project root, only in that clean environment:

```sh
./setup.sh --check --legacy && ./setup.sh --execute --legacy && ./start.sh --legacy
```

For an already provisioned checkout, use `./setup.sh --check --legacy` and `./start.sh --legacy` only. Never delete working databases or keys to force setup to proceed. The launcher runs in the foreground; the UI is at http://127.0.0.1:3000.

## Preliminary experimental results

| Measurement | Observed result |
| --- | ---: |
| Signed HTTP workflow, no AI inference (7 trials) | 98.268 ms median |
| Minimum / maximum workflow latency | 81.348 / 373.565 ms |
| Invalid requests rejected | 15/15 |
| Authorized control requests accepted | 4/4 |
| Counted sensitive-field occurrences in protected responses | 0 |
| Signed receipt recovery interval (one successful timed trial) | 1,939.177 ms |
| Lost handoff recovery interval (one successful timed trial) | 2,828.426 ms |

These are local prototype observations, not a security certification or a performance comparison against equivalently deployed baselines. Least-privilege task-specific tools also exposed zero counted sensitive fields. Two incomplete recovery experiments are retained in the evidence. See [Evaluation](docs/EVALUATION.md) for the measurements and methodology.

## Documentation

- [Installation and operation](docs/INSTALLATION.md)
- [Architecture and threat model](docs/ARCHITECTURE.md)
- [Experimental evaluation](docs/EVALUATION.md)
- [Security and vulnerability reporting](SECURITY.md)
- [Release readiness](docs/RELEASE-CHECKLIST.md)

## License

A distribution license has not yet been selected by the project owner. No open-source license or permission to redistribute is implied by this draft. Resolve licensing and third-party notices before public release.
