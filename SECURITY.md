# Security policy

OPAQRA is a local research prototype. Do not use real confidential records, payments or operational secrets. Do not expose Docker, Ollama, development APIs, dashboard or operator endpoints to the internet.

## Responsible reporting
Before public release, enable GitHub private vulnerability reporting in the new repository. Use its Security tab / Report a vulnerability when enabled, or a separately agreed private maintainer channel. Do not post sensitive details or credentials in public issues. Include affected commit or release, synthetic reproduction, expected/observed behavior and impact. No response SLA or production support is offered. Enable and verify the reporting channel before publication.

## Trust and limitations
Resource implementations, administrator, identity keys, host/coordinator and non-rollback storage are trusted. A valid authorized caller may act within its granted scope. Encrypted handoffs do not hide all metadata. Signing requests is not transport encryption. Signed checkpoints authenticate a selected prefix, not immutable storage. Stage registry recovery is restricted; it does not guarantee general distributed exactly-once or liveness. Timing experiments do not establish universal noninterference.

## Release hygiene
Never commit keys, tokens, tickets, runtime state, live databases, telemetry, recovery bundles, dependency installations or original private evidence. Generate fresh credentials for each environment. Review original source ownership and all outgoing files; automated scans are heuristic. Preserve prior experimental hashes and disclose release differences. Report suspected credential exposure privately and assess key rotation before further sharing.
