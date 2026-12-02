# Phase 28.5.3 — staged V2 migration candidate

Requires Phase 28.5.1 and Phase 28.5.2 core patches already applied to the separate research/core-hardening worktree. Do not apply the previous staged-migration-preview.patch. Never apply to the original running checkout.

The candidate migrates the staged API and eight direct staged clients/tests to V2. StagedRequestSigner dispatches only five fixed POST routes to ResourceRequestSigner with an explicit configured recipient. Start and HR execute bind HR; payroll execute binds PAYROLL; notification execute and receipt bind NOTIFICATION. The recipient is the service receiving the request, not the resource named in its response. Unknown routes fail closed. The stage API uses ResourceRequestVerifier with its local RESOURCE and retains the existing stage_nonces.db. Internal encrypted handoffs and administrator tickets remain separate protocols. V1 legacy callers are unchanged. Host SDK and staged smoke test disable redirects; isolated SDK already did.

Source provenance: exact RC1 archive for the stage API, host SDK, proof core and staged API test; earlier supplied source packages for the isolated SDK, benchmarks and recovery tests. The read-only check_migration.py compares all ten preimage SHA-256 digests (ignoring trailing newline bytes only) and runs git apply --check. If any mismatch, stop and export those tracked source files from RC1; do not force or fuzzy-apply. A successful check is not an integration test. Inspect the diff before applying.

Commands, from the separate worktree with the original host venv interpreter:

    python -B deployment/research/proof_migration/check_migration.py
    git apply deployment/research/proof_migration/staged-v2.patch
    python -B deployment/research/proof_migration/test_migration.py
    python -B deployment/research/resource_proof/test_resource_proof.py
    python -B deployment/research/hardening/test_sqlite_lifecycle.py
    python -B deployment/benchmark/test_adversarial.py
    git diff --check

Use && to stop at any failure. No live benchmark/recovery tests yet. No Docker rebuild or launch using existing fixed image tags, project names or ports. MCP inherits the isolated SDK through its image, but must be tested. The Security Lab source from an earlier archive targets legacy /workflow/references; confirm its current tracked version before deployment. All direct callers and indirect consumers need review against the complete tracked release. No new runtime keys, tickets, databases or journal changes are needed for these offline tests. V2 report labels are added to the live and adversarial benchmark records; new comparison reports must be separated from RC1 by release/protocol. Preserve original reports. Source check and mocked HTTP tests do not establish live migration success. Query and transport identity binding are outside this patch. 
