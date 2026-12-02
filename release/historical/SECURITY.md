# Security policy (prototype)

OPAQRA is a local research prototype, not a supported production service. Use synthetic data only. Keep Docker, Ollama and host APIs on the intended local environment; do not expose the development frontend or operator endpoints to the public internet.

## Responsible reporting

A public security-reporting channel has not yet been established. Before publishing, the maintainer should configure a private vulnerability-reporting mechanism on the hosting platform and provide its location here. Until then, use a trusted private channel to contact the maintainer. Do not publish working credentials, sensitive records, exploit data or private runtime logs in an issue. Describe the affected version, reproduction conditions and impact using synthetic data.

No response SLA or supported version policy is currently offered.

## Credential hygiene

Never commit `.opaqra_lab/`, private keys, authorization tickets, operator tokens, recovery bundles, local databases, deployment state, telemetry, logs, virtual environments or backups. Review both staged contents and Git history, not only filenames. Keep the audit public key, pinned checkpoint and trust record in trusted separate storage. Runtime credentials must be freshly generated on each installation. If exposure is suspected, stop using the affected identity and assess rotation and history remediation before publishing.

## Known limitations

See [Architecture](docs/ARCHITECTURE.md) for the threat assumptions and [Evaluation](docs/EVALUATION.md) for the scope of verified tests. Do not treat a passing test suite, zero counted sensitive fields or signed audit checkpoints as proof of comprehensive security. General crash recovery, global atomicity, secure erasure and formal privacy guarantees are not implemented.
