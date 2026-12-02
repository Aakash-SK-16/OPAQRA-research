# Prototype release checklist

## Evidence already observed

- [x] Existing installation health checks (nine monitoring endpoints).
- [x] TypeScript compilation of existing frontend.
- [x] Live protected, recovery, adversarial and audit checkpoint demonstrations within documented scope.
- [x] Preliminary filename and pattern scan of 149 candidate files (zero reported findings before setup/docs additions).
- [x] Existing-environment setup refusal and unified Launch startup/duplicate lock protection.

## Release gates still open

- [ ] Verify portable Ledger trust status explicitly and ensure pinned public key/checkpoint digest are installation-local; preserve trusted backups.
- [ ] Verify fresh installation end-to-end in an isolated clean macOS / Docker Desktop environment, including image builds, actual workflow, Lens and shutdown.
- [ ] Verify all new scripts and dependency manifests against the final candidate tree. Review Docker build context exclusions and dependencies.
- [ ] Review staged files and run a stronger credential scan, including relevant history; inspect results manually. Review files for embedded tokens, user paths and personal data.
- [ ] Choose license with maintainer approval, review third-party notices, and configure a private security reporting channel.
- [ ] Review README and documentation against fresh-install evidence. Keep legacy/staged mode distinctions explicit.
- [ ] Review any experimental files before explicitly adding sanitized aggregate results. Do not publish private keys, tickets, raw reference values or operational databases.
- [ ] Decide release version after clean-install validation; use a pre-release label if experimental limitations remain.
- [ ] Create remote only after review, preferably private initially. Inspect history and staged contents before first push; public visibility is a separate decision.

The documentation package does not change source code, provision a remote, select a license, or execute any Git operation. A clean installation has not yet been demonstrated. The current environment's successful source check is not a fresh installation test.
