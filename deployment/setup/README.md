# OPAQRA setup (macOS / Docker Desktop prototype)

Install this patch alongside the portable Ledger update and existing Launch source.

## Existing development checkout

Run `./setup.sh --check --legacy` only. This reads required source paths and reports existing runtime directories. Run `.venv/bin/python deployment/setup/test_setup.py` to test provisioning with disposable files. Do not run the fresh provisioning command here.

## Fresh isolated installation

Use a fresh source checkout and a separate clean local Docker Desktop environment (not merely another directory on the current Docker daemon). The existing Compose project names, image tags and ports are fixed. Setup refuses existing runtime paths, existing project containers, existing image tags and occupied application ports. It does not delete anything. Do not use sudo or a remote Docker endpoint. Have Python 3.12+ (reference 3.14.6), Node/npm, Docker Desktop with Compose, Ollama and network access for dependencies. The reference versions are recorded in the host requirements; transitive Python dependencies, container base images and container pip installs are not fully locked. Ensure Ollama is running locally and `ollama pull qwen3:4b` has completed before setup.

```
./setup.sh --check --legacy
./setup.sh --execute --legacy
./start.sh --legacy
```

Omit `--legacy` from all three commands for staged-only mode. Setup creates the default `.venv`, uses npm ci, generates the synthetic data and independent keys using the original scripts, copies the agent public key to the shared resource public directory, builds the five images from allowlisted source files and creates (but does not start) Compose services. The isolated agent and MCP images are built but their on-demand containers are not created or executed; use the existing authorization and MCP commands when needed. The optional independent host MCP client environment is not provisioned by this installer. No signed workflow authorization is generated. The launcher is foreground and requires a working host Ollama gateway. These steps do not constitute a full clean-install validation until executed on a separate machine/environment.

If installation fails part-way, inspect the local error and preserve partial runtime. The installer intentionally refuses subsequent execution against partially provisioned state. No automatic deletion, rotation or resume is implemented.

## Audit trust after first launch

The new audit identity is generated but unpinned. Ledger requires at least one Trace record per resource. After a normal authorized demonstration or a rejected unsigned POST to each resource execute endpoint (expected 401), explicitly seal a genesis checkpoint and pin it using the new installation's public fingerprint. Never reuse the developer's old trust record or fingerprint. Preserve public key, checkpoint and trust record in trusted independent storage. The setup does not claim that prior unsealed records are authenticated.
